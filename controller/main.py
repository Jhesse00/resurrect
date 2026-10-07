import asyncio
import ipaddress
import time
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError

from controller.agents.orchestrator import (
    Orchestrator,
    escalate,
    record,
    stage,
    transition,
)
from controller.agents.verifier import qualifies
from controller.api.session import identity, issue_cookie, password_valid, read_cookie
from controller.config import Settings
from controller.db.database import database
from controller.db.models import Approval, Device, Event, HeartbeatRecord, Incident
from shared.contracts import (
    Decision,
    ExecutionGrant,
    Heartbeat,
    Job,
    Login,
    Plan,
    Profile,
    State,
)
from shared.security import (
    ReplayStore,
    TransportMiddleware,
    grant_signature,
    require_role,
)
from shared.views import (
    ApprovalView,
    DeviceView,
    EventView,
    HeartbeatView,
    IncidentDetail,
    IncidentView,
)


def serialize(row):
    return {
        column.name: getattr(row, column.name)
        for column in row.__table__.columns
        if column.name != "approved_job"
    }


def create_app(settings: Settings, orchestrator_enabled=True, bridge=None):
    db = database(settings.data_dir)
    replay = ReplayStore(settings.data_dir / "replay.sqlite")
    orchestrator = Orchestrator(settings, db, bridge=bridge) if orchestrator_enabled else None

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(orchestrator.run()) if orchestrator else None
        yield
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await orchestrator.bridge.close()
        replay.db.close()
        db.kw["bind"].dispose()

    app = FastAPI(title="Resurrect Controller", lifespan=lifespan)
    app.state.db = db
    app.state.settings = settings
    app.state.replay = replay
    app.add_middleware(
        TransportMiddleware,
        keys=settings.keys,
        replay=replay,
        networks=settings.networks,
        public_prefixes=("/api/", "/assets/", "/docs", "/openapi.json", "/favicon.ico"),
    )

    @app.exception_handler(StaleDataError)
    async def conflict(request, exc):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            {"detail": "State changed concurrently; reload before retrying"},
            status_code=409,
        )

    @app.post("/api/session")
    def login(value: Login, request: Request, response: Response):
        if request.headers.get("origin") != settings.origin:
            raise HTTPException(403, "Origin mismatch")
        user = settings.users.get(value.username)
        valid = password_valid(
            value.password,
            user["password_hash"] if user else "00" * 16 + ":" + "00" * 64,
        )
        with db() as session:
            record(
                session,
                "login",
                {"username": value.username, "success": bool(user and valid)},
            )
            session.commit()
        if not user or not valid:
            raise HTTPException(401, "Invalid login")
        response.set_cookie(
            "resurrect_session",
            issue_cookie(value.username, settings.session_secret),
            secure=True,
            httponly=True,
            samesite="strict",
            max_age=3600,
        )
        return {"username": value.username, "role": user["role"]}

    @app.get("/api/session")
    def me(request: Request):
        return identity(request, settings)

    @app.delete("/api/session")
    def logout(request: Request, response: Response):
        identity(request, settings)
        response.delete_cookie("resurrect_session", secure=True, httponly=True, samesite="strict")
        return {"logged_out": True}

    @app.get("/api/discovery")
    async def discovery(request: Request):
        identity(request, settings, ("administrator", "operator"))
        if not orchestrator:
            raise HTTPException(503, "Orchestrator disabled")
        data = await orchestrator.bridge.request("GET", "/v1/discovery")
        return {**data, "qualification_mode": settings.qualification_mode}

    @app.post("/api/devices/{device_id}/register")
    async def register(device_id: UUID, request: Request):
        who = identity(request, settings, ("administrator",))
        if not orchestrator:
            raise HTTPException(503, "Orchestrator disabled")
        discovery = await orchestrator.bridge.request("GET", "/v1/discovery")
        profile = next(
            (
                Profile.model_validate(x)
                for x in discovery["profiles"]
                if x["device_id"] == str(device_id)
            ),
            None,
        )
        if not profile or (not profile.qualified and not settings.qualification_mode):
            raise HTTPException(409, "Device has not passed bridge-side qualification")
        if str(profile.vm_id) not in {item["vm_id"] for item in discovery["vms"]}:
            raise HTTPException(409, "Allowlisted VM is not present in real hypervisor discovery")
        with db() as session:
            if session.get(Device, str(device_id)):
                raise HTTPException(409, "Device already enrolled")
            device = Device(id=str(device_id), profile=profile.model_dump(mode="json"))
            session.add(device)
            record(
                session,
                "device_registered",
                {"actor": who["username"], "profile": device.profile},
                device,
            )
            session.commit()
        return serialize(device)

    @app.post("/api/devices/{device_id}/qualify")
    async def qualify_device(device_id: UUID, request: Request):
        who = identity(request, settings, ("administrator",))
        if not orchestrator:
            raise HTTPException(503, "Orchestrator disabled")
        discovered = await orchestrator.bridge.request("GET", "/v1/discovery")
        profile = next(
            (
                Profile.model_validate(x)
                for x in discovered["profiles"]
                if x["device_id"] == str(device_id)
            ),
            None,
        )
        if not profile or not profile.qualified:
            raise HTTPException(409, "Bridge qualification evidence has not passed")
        with db() as session:
            device = session.get(Device, str(device_id))
            if not device or device.incident_id:
                raise HTTPException(409, "Device missing or incident active")
            old = Profile.model_validate(device.profile)
            if old.vm_id != profile.vm_id or old.disk != profile.disk:
                raise HTTPException(409, "Identity changed; re-enrollment required")
            device.profile = profile.model_dump(mode="json")
            record(
                session,
                "lab_qualified",
                {"actor": who["username"], "profile": device.profile},
                device,
            )
            session.commit()
        return serialize(device)

    @app.get("/api/devices", response_model=list[DeviceView])
    def devices(request: Request):
        identity(request, settings)
        with db() as session:
            return [serialize(x) for x in session.scalars(select(Device))]

    @app.get("/api/incidents", response_model=list[IncidentView])
    def incidents(request: Request):
        identity(request, settings)
        with db() as session:
            return [
                serialize(x)
                for x in session.scalars(
                    select(Incident).order_by(Incident.opened_at.desc()).limit(100)
                )
            ]

    @app.get("/api/incidents/{incident_id}", response_model=IncidentDetail)
    def incident_detail(incident_id: UUID, request: Request):
        identity(request, settings)
        with db() as session:
            incident = session.get(Incident, str(incident_id))
            if not incident:
                raise HTTPException(404, "Unknown incident")
            return {
                "incident": serialize(incident),
                "approvals": [
                    serialize(x)
                    for x in session.scalars(
                        select(Approval).where(Approval.incident_id == str(incident_id))
                    )
                ],
                "events": [
                    serialize(x)
                    for x in session.scalars(
                        select(Event)
                        .where(Event.incident_id == str(incident_id))
                        .order_by(Event.id)
                    )
                ],
            }

    @app.get("/api/approvals", response_model=list[ApprovalView])
    def approvals(request: Request):
        identity(request, settings)
        with db() as session:
            return [
                serialize(x)
                for x in session.scalars(
                    select(Approval).order_by(Approval.expires_at.desc()).limit(100)
                )
            ]

    @app.get("/api/incidents/{incident_id}/artifacts/{digest}")
    def incident_artifact(incident_id: UUID, digest: str, request: Request):
        from fastapi.responses import FileResponse

        from shared.artifacts import ArtifactStore

        identity(request, settings)
        with db() as session:
            incident = session.get(Incident, str(incident_id))
            if not incident:
                raise HTTPException(404, "Incident not found")
            events = session.scalars(
                select(Event).where(
                    Event.incident_id == str(incident_id), Event.kind == "artifacts_collected"
                )
            )
            known = any(
                a["sha256"] == digest for event in events for a in event.payload["artifacts"]
            )
            if not known:
                raise HTTPException(404, "Artifact is not part of this incident")
            path = ArtifactStore(settings.data_dir / "artifacts").path(
                incident.device_id, incident.session_id, digest
            )
            if not path.is_file():
                raise HTTPException(404, "Artifact not collected")
            return FileResponse(path, filename=f"{digest}.log", media_type="text/plain")

    @app.post("/api/approvals/{approval_id}/decision")
    def decide(approval_id: UUID, value: Decision, request: Request):
        who = identity(request, settings, ("administrator", "operator"))
        with db() as session:
            approval = session.get(Approval, str(approval_id))
            if not approval or approval.decision or approval.expires_at < time.time():
                raise HTTPException(409, "Approval missing, expired, or already decided")
            incident = session.get(Incident, approval.incident_id)
            device = session.get(Device, incident.device_id)
            plan = Plan.model_validate(incident.plan)
            if (
                incident.stage != "approval"
                or value.digest != approval.digest
                or plan.digest() != approval.digest
            ):
                raise HTTPException(409, "Plan changed; reload evidence and approval")
            if (
                plan.evidence_revision != incident.evidence_revision
                or str(plan.session_id) != incident.session_id
            ):
                raise HTTPException(409, "Evidence or session changed")
            if device.last_seen and time.time() - device.last_seen < settings.unreachable_after:
                raise HTTPException(
                    409,
                    "Endpoint is responding; reconcile before authorizing recovery mutation",
                )
            approval.decision = "approved" if value.approve else "denied"
            approval.actor, approval.decided_at = who["username"], time.time()
            record(
                session,
                "approval_decided",
                {
                    "approval_id": approval.id,
                    "decision": approval.decision,
                    "actor": approval.actor,
                    "digest": approval.digest,
                },
                device,
                incident,
            )
            if not value.approve:
                escalate(session, device, incident, "Human denied recovery operation")
            else:
                grant = ExecutionGrant(
                    plan=plan,
                    approval_id=approval_id,
                    expires_at=approval.expires_at,
                    approved_by=who["username"],
                    signature="0" * 128,
                )
                grant.signature = grant_signature(grant, settings.grant_secret)
                job = Job(
                    operation_id=uuid4(),
                    device_id=plan.device_id,
                    session_id=plan.session_id,
                    tool=plan.tool,
                    parameters=plan.parameters,
                    grant=grant,
                )
                incident.operation_id = str(job.operation_id)
                incident.approved_job = job.model_dump(mode="json")
                stage(incident, "dispatch")
            session.commit()
        return {"decision": approval.decision, "operation_id": incident.operation_id}

    @app.post("/api/incidents/{incident_id}/reconcile")
    async def reconcile(incident_id: UUID, request: Request):
        who = identity(request, settings, ("administrator", "operator"))
        if not orchestrator:
            raise HTTPException(503, "Orchestrator disabled")
        with db() as session:
            incident = session.get(Incident, str(incident_id))
            if not incident or incident.stage != "escalated":
                raise HTTPException(409, "Only an escalated incident can be reconciled")
            device = session.get(Device, incident.device_id)
            observed = await orchestrator.bridge.request("GET", f"/v1/devices/{device.id}/state")
            if observed.get("session") or observed["hypervisor"].get("VMState") != "running":
                raise HTTPException(
                    409, "Finish manual reconciliation and close WinPE session before verification"
                )
            incident.challenge = str(uuid4())
            incident.verify_started = time.time()
            incident.verify_count = 0
            incident.failure = None
            incident.outcome = None
            stage(incident, "windows_wait")
            transition(
                session,
                device,
                State.REBOOTING,
                "Operator requested verification after manual reconciliation",
                incident,
            )
            record(
                session,
                "manual_reconciliation",
                {"actor": who["username"], "hypervisor": observed},
                device,
                incident,
            )
            session.commit()
        return {"verification_requested": True}

    @app.get("/api/events", response_model=list[EventView])
    def events(request: Request, after: int = 0):
        identity(request, settings)
        with db() as session:
            return [
                serialize(x)
                for x in session.scalars(
                    select(Event).where(Event.id > after).order_by(Event.id).limit(500)
                )
            ]

    @app.get("/api/devices/{device_id}/heartbeats", response_model=list[HeartbeatView])
    def heartbeats(device_id: UUID, request: Request):
        identity(request, settings)
        with db() as session:
            return [
                serialize(x)
                for x in session.scalars(
                    select(HeartbeatRecord)
                    .where(HeartbeatRecord.device_id == str(device_id))
                    .order_by(HeartbeatRecord.id.desc())
                    .limit(100)
                )
            ]

    @app.post("/v1/heartbeats")
    def heartbeat(value: Heartbeat, request: Request):
        require_role(request, "endpoint", str(value.device_id))
        now = time.time()
        with db() as session:
            device = session.get(Device, str(value.device_id))
            if not device:
                raise HTTPException(404, "Device not enrolled")
            if device.boot_id == value.boot_id and value.sequence <= device.sequence:
                raise HTTPException(409, "Heartbeat sequence did not advance")
            # A prior boot ID cannot be replayed as a newly booted guest.
            if device.boot_id and device.boot_id != value.boot_id:
                prior = session.scalars(
                    select(HeartbeatRecord).where(HeartbeatRecord.device_id == device.id)
                ).all()
                if any(x.payload["boot_id"] == value.boot_id for x in prior):
                    raise HTTPException(409, "Old boot session")
            previous_seen = device.last_seen
            previous_boot = device.boot_id
            device.last_seen, device.boot_id, device.sequence = (
                now,
                value.boot_id,
                value.sequence,
            )
            device.health = value.health.model_dump(mode="json")
            session.add(
                HeartbeatRecord(
                    device_id=device.id,
                    received_at=now,
                    payload=value.model_dump(mode="json"),
                )
            )
            incident = session.get(Incident, device.incident_id) if device.incident_id else None
            if not incident:
                if value.health.required_services and value.health.storage_writable:
                    transition(
                        session,
                        device,
                        State.HEALTHY,
                        "Authenticated endpoint telemetry received",
                    )
                elif device.state == State.HEALTHY:
                    transition(session, device, State.DEGRADED, "Endpoint health check failed")
            elif incident.stage == "windows_wait":
                if previous_boot != value.boot_id:
                    incident.verify_count = 0
                if value.boot_id != incident.old_boot_id and device.state == State.REBOOTING:
                    transition(
                        session,
                        device,
                        State.VERIFYING,
                        "Fresh Windows boot observed",
                        incident,
                    )
                if previous_seen is None or now - previous_seen > settings.heartbeat_interval * 2:
                    incident.verify_count = 0
                if value.health.check_id and str(value.health.check_id) == incident.challenge:
                    if not qualifies(
                        value,
                        incident.challenge,
                        incident.verify_started,
                        incident.old_boot_id,
                        now,
                    ):
                        escalate(
                            session,
                            device,
                            incident,
                            "Post-reboot health verification failed",
                        )
                    else:
                        incident.verify_count += 1
                        record(
                            session,
                            "verification_progress",
                            {
                                "healthy_heartbeats": incident.verify_count,
                                "health": value.health.model_dump(mode="json"),
                            },
                            device,
                            incident,
                        )
                        if incident.verify_count >= 6:
                            transition(
                                session,
                                device,
                                State.HEALTHY,
                                "All post-reboot verification gates passed",
                                incident,
                            )
                            incident.outcome, incident.closed_at = (
                                "verified_recovery",
                                now,
                            )
                            stage(incident, "closed")
                            device.incident_id = None
                            record(
                                session,
                                "incident_closed",
                                {
                                    "outcome": incident.outcome,
                                    "duration_seconds": now - incident.opened_at,
                                },
                                device,
                                incident,
                            )
                else:
                    incident.verify_count = 0
            record(
                session,
                "heartbeat",
                {"boot_id": value.boot_id, "health": device.health},
                device,
                incident,
            )
            session.commit()
            return {
                "accepted": True,
                "verification": {
                    "check_id": incident.challenge,
                    "issued_at": incident.verify_started,
                }
                if incident and incident.stage == "windows_wait"
                else None,
            }

    @app.websocket("/api/ws")
    async def websocket(socket: WebSocket):
        if socket.url.scheme != "wss" or socket.headers.get("origin") != settings.origin:
            await socket.close(code=1008)
            return
        try:
            address = ipaddress.ip_address(socket.client.host)
            if not any(address in ipaddress.ip_network(x) for x in settings.networks):
                raise ValueError("Peer is not allowlisted")
            read_cookie(socket.cookies.get("resurrect_session", ""), settings)
            cursor = max(0, int(socket.query_params.get("after", "0")))
        except (HTTPException, ValueError):
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            while True:
                read_cookie(socket.cookies.get("resurrect_session", ""), settings)
                with db() as session:
                    rows = list(
                        session.scalars(
                            select(Event).where(Event.id > cursor).order_by(Event.id).limit(100)
                        )
                    )
                    for row in rows:
                        await socket.send_json(serialize(row))
                        cursor = row.id
                if not rows:
                    await socket.send_json({"kind": "keepalive", "at": time.time()})
                await asyncio.sleep(1)
        except (WebSocketDisconnect, HTTPException, RuntimeError):
            await socket.close()

    if settings.dashboard_dir and settings.dashboard_dir.exists():
        app.mount(
            "/",
            StaticFiles(directory=settings.dashboard_dir, html=True),
            name="dashboard",
        )
        # Dashboard routes are unauthenticated assets; all API data still requires a session.
        for middleware in app.user_middleware:
            if middleware.cls is TransportMiddleware:
                middleware.kwargs["public_prefixes"] += ("/",)
    original_openapi = app.openapi

    def openapi():
        from pydantic.json_schema import models_json_schema

        from shared.contracts import Diagnosis, JobResult, Scan

        _, extra = models_json_schema(
            [(x, "validation") for x in (Plan, Profile, Job, Scan, Diagnosis, JobResult)]
        )
        import json

        schemas = json.loads(
            json.dumps(extra["$defs"]).replace("#/$defs/", "#/components/schemas/")
        )
        document = original_openapi()
        document.setdefault("components", {}).setdefault("schemas", {}).update(schemas)
        return document

    app.openapi = openapi
    return app


def app_factory():
    return create_app(Settings.load())
