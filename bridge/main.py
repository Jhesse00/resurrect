import asyncio
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request

from bridge.config import BridgeSettings
from bridge.hypervisor.virtualbox import VirtualBox
from shared.artifacts import ArtifactStore
from shared.contracts import (
    ArtifactChunk,
    ArtifactCommit,
    Job,
    JobResult,
    Profile,
    RecoveryHello,
    Tool,
)
from shared.ledger import Ledger
from shared.security import ReplayStore, TransportMiddleware, require_role, verify_grant


def create_app(settings: BridgeSettings, hypervisor=None):
    ledger = Ledger(settings.data_dir / "bridge.sqlite", recover_running=True)
    replay = ReplayStore(settings.data_dir / "replay.sqlite")
    artifacts = ArtifactStore(settings.data_dir / "artifacts")
    vbox = hypervisor or VirtualBox(settings.vboxmanage)

    def validate(job: Job):
        if job.tool == Tool.REBOOT:
            raise ValueError("Return to Windows uses the successful repair's finalize operation")
        profile, local = settings.entry(str(job.device_id))
        if not profile.qualified and not (settings.qualification_mode and job.tool == Tool.SCAN):
            raise ValueError("Lab qualification has not passed")
        if job.tool not in (Tool.SCAN,):
            if not job.grant:
                raise ValueError("Mutation requires a signed human approval")
            verify_grant(job.grant, settings.grant_public_key)
            plan = job.grant.plan
            if (
                plan.device_id != job.device_id
                or plan.session_id != job.session_id
                or plan.tool != job.tool
                or plan.parameters != job.parameters
            ):
                raise ValueError("Execution does not match the approved plan")
        if job.tool not in (Tool.BOOT,):
            active = ledger.session(str(job.device_id))
            if not active or active["id"] != str(job.session_id):
                raise ValueError("Recovery session changed")
        if job.tool == Tool.SNAPSHOT and job.parameters.snapshot_id != profile.baseline_snapshot:
            raise ValueError("Unqualified snapshot")
        return profile, local

    async def host_worker():
        while True:
            for device, session in ledger.host_jobs():
                job = ledger.claim(device, session, host=True)
                if job:
                    try:
                        profile, local = validate(job)
                        if job.tool == Tool.BOOT:
                            ledger.open_session(device, session)
                            await asyncio.to_thread(vbox.boot_recovery, profile, local)
                        else:
                            await asyncio.to_thread(
                                vbox.restore, profile, local, job.parameters.snapshot_id
                            )
                        ledger.complete(
                            JobResult(
                                operation_id=job.operation_id,
                                session_id=job.session_id,
                                status="succeeded",
                                output={"vm": vbox.inspect(profile.vm_id)},
                            )
                        )
                    except Exception as exc:
                        ledger.complete(
                            JobResult(
                                operation_id=job.operation_id,
                                session_id=job.session_id,
                                status="uncertain",
                                error=str(exc)[:4000],
                            )
                        )
            await asyncio.sleep(1)

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(host_worker())
        yield
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        ledger.db.close()
        replay.db.close()

    app = FastAPI(title="Resurrect Recovery Bridge", lifespan=lifespan)
    app.state.ledger = ledger
    app.add_middleware(
        TransportMiddleware,
        keys=settings.keys,
        replay=replay,
        networks=settings.networks,
    )

    @app.get("/v1/discovery")
    def discovery(request: Request):
        require_role(request, "controller")
        allowed = {str(Profile.model_validate(x["profile"]).vm_id) for x in settings.devices}
        return {
            "vms": [x for x in vbox.discover() if x["vm_id"] in allowed],
            "profiles": [x["profile"] for x in settings.devices],
        }

    @app.get("/v1/devices/{device_id}/state")
    def state(device_id: UUID, request: Request):
        require_role(request, "controller")
        profile, _ = settings.entry(str(device_id))
        exists = str(profile.vm_id) in {item["vm_id"] for item in vbox.discover()}
        return {
            "hypervisor": vbox.inspect(profile.vm_id) if exists else {"VMState": "absent"},
            "exists": exists,
            "session": ledger.session(str(device_id)),
        }

    @app.post("/v1/jobs")
    def submit(job: Job, request: Request):
        require_role(request, "controller")
        try:
            existing = ledger.get(str(job.operation_id))
            if not existing:
                validate(job)
            ledger.submit(job)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return ledger.get(str(job.operation_id))

    @app.get("/v1/jobs/{operation_id}")
    def status(operation_id: UUID, request: Request):
        require_role(request, "controller")
        value = ledger.get(str(operation_id))
        if not value:
            raise HTTPException(404, "Unknown operation")
        return value

    @app.post("/v1/jobs/{operation_id}/finalize")
    def finalize(operation_id: UUID, request: Request):
        require_role(request, "controller")
        value = ledger.get(str(operation_id))
        if not value or value["status"] != "succeeded":
            raise HTTPException(409, "Repair has not completed")
        job = Job.model_validate(value["job"])
        if job.tool not in (Tool.BCD, Tool.SFC, Tool.UPDATE, Tool.SNAPSHOT):
            raise HTTPException(
                409, "Only a successful approved repair authorizes return to Windows"
            )
        profile, local = settings.entry(str(job.device_id))
        active = ledger.session(str(job.device_id))
        if not active or active["id"] != str(job.session_id):
            # Repeated finalize must not power-cycle a now-healthy Windows guest.
            return {
                "status": "session_closed",
                "hypervisor": vbox.inspect(profile.vm_id),
            }
        # Persist a unique finalize intent using a separate idempotency ledger.
        final_id = f"finalize:{operation_id}"
        with ledger.lock, ledger.db:
            row = ledger.db.execute(
                "SELECT operation FROM grants WHERE id=?", (final_id,)
            ).fetchone()
            if row:
                raise HTTPException(409, "Finalize outcome uncertain; inspect VM before retrying")
            ledger.db.execute("INSERT INTO grants VALUES (?,?)", (final_id, str(operation_id)))
            ledger.audit("normal_boot_requested", {"operation_id": str(operation_id)})
        vbox.boot_windows(profile, local)
        ledger.close_session(str(job.device_id))
        return {"status": "boot_requested", "hypervisor": vbox.inspect(profile.vm_id)}

    @app.get("/v1/agent/{device_id}/session")
    def agent_session(device_id: UUID, request: Request):
        require_role(request, "recovery", str(device_id))
        profile, _ = settings.entry(str(device_id))
        session = ledger.session(str(device_id))
        if not session:
            raise HTTPException(409, "No authorized recovery session")
        return {"session_id": session["id"], "profile": profile.model_dump(mode="json")}

    @app.post("/v1/agent/hello")
    def hello(value: RecoveryHello, request: Request):
        require_role(request, "recovery", str(value.device_id))
        try:
            ledger.touch(str(value.device_id), str(value.session_id))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"accepted": True}

    @app.get("/v1/agent/{device_id}/{session_id}/job")
    def agent_job(device_id: UUID, session_id: UUID, request: Request):
        require_role(request, "recovery", str(device_id))
        try:
            ledger.touch(str(device_id), str(session_id))
            job = ledger.claim(str(device_id), str(session_id))
            if job:
                validate(job)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"job": job.model_dump(mode="json") if job else None}

    @app.post("/v1/agent/result")
    def agent_result(value: JobResult, request: Request):
        job = ledger.get(str(value.operation_id))
        if not job:
            raise HTTPException(404, "Unknown operation")
        require_role(request, "recovery", job["job"]["device_id"])
        if job["job"]["tool"] in (Tool.BOOT.value, Tool.SNAPSHOT.value):
            raise HTTPException(403, "Recovery agent cannot report hypervisor action results")
        try:
            ledger.complete(value)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"accepted": True}

    def artifact_session(request, device_id, session_id):
        require_role(request, "recovery", str(device_id))
        active = ledger.session(str(device_id))
        if not active or active["id"] != str(session_id):
            raise HTTPException(409, "Inactive recovery session")

    @app.post("/v1/agent/{device_id}/{session_id}/artifacts/{digest}/commit")
    def artifact_commit(
        device_id: UUID, session_id: UUID, digest: str, value: ArtifactCommit, request: Request
    ):
        artifact_session(request, device_id, session_id)
        try:
            artifacts.commit(str(device_id), str(session_id), digest, value.chunks)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"accepted": True}

    @app.post("/v1/agent/{device_id}/{session_id}/artifacts/{digest}/{index}")
    def artifact_put(
        device_id: UUID,
        session_id: UUID,
        digest: str,
        index: int,
        value: ArtifactChunk,
        request: Request,
    ):
        artifact_session(request, device_id, session_id)
        try:
            artifacts.put(str(device_id), str(session_id), digest, index, value.content)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"accepted": True}

    @app.get("/v1/artifacts/{device_id}/{session_id}/{digest}/{index}")
    def artifact_get(device_id: UUID, session_id: UUID, digest: str, index: int, request: Request):
        require_role(request, "controller")
        settings.entry(str(device_id))
        try:
            return artifacts.get(str(device_id), str(session_id), digest, index)
        except (ValueError, OSError) as exc:
            raise HTTPException(404, "Artifact not available") from exc

    return app


def app_factory():
    return create_app(BridgeSettings.load())
