import asyncio
import logging
import time
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError

from controller.agents.diagnostic import DiagnosticAgent
from controller.agents.health import heartbeat_state
from controller.agents.planner import make_plan
from controller.config import Settings
from controller.db.models import Approval, Device, Event, Incident
from controller.memory.retrieval import previous_incidents
from shared.artifacts import ArtifactStore, download
from shared.client import SignedClient
from shared.contracts import Job, Plan, Profile, Scan, State, Tool

log = logging.getLogger(__name__)


def record(
    session,
    kind: str,
    payload: dict,
    device: Device | None = None,
    incident: Incident | None = None,
):
    session.add(
        Event(
            kind=kind,
            payload=payload,
            device_id=device.id if device else None,
            incident_id=incident.id if incident else None,
        )
    )


ALLOWED = {
    State.UNKNOWN: {State.HEALTHY, State.DEGRADED, State.UNREACHABLE},
    State.HEALTHY: {State.DEGRADED, State.UNREACHABLE, State.ESCALATED},
    State.DEGRADED: {State.HEALTHY, State.UNREACHABLE, State.ESCALATED},
    State.UNREACHABLE: {State.OS_FAILURE, State.HEALTHY, State.ESCALATED},
    State.OS_FAILURE: {State.DIAGNOSING, State.ESCALATED},
    State.DIAGNOSING: {State.AWAITING_APPROVAL, State.ESCALATED},
    State.AWAITING_APPROVAL: {State.RECOVERY_BOOT, State.RECOVERING, State.ESCALATED},
    State.RECOVERY_BOOT: {State.DIAGNOSING, State.ESCALATED},
    State.RECOVERING: {State.REBOOTING, State.ESCALATED},
    State.REBOOTING: {State.VERIFYING, State.ESCALATED},
    State.VERIFYING: {State.HEALTHY, State.ESCALATED},
    State.ESCALATED: {State.REBOOTING},  # Explicit operator reconciliation only.
}


def transition(
    session,
    device: Device,
    target: State,
    reason: str,
    incident: Incident | None = None,
):
    old = State(device.state)
    if old == target:
        return
    if target not in ALLOWED[old]:
        raise ValueError(f"Forbidden transition {old} -> {target}")
    device.state = target.value
    record(
        session,
        "state_transition",
        {"from": old.value, "to": target.value, "reason": reason},
        device,
        incident,
    )


def stage(incident: Incident, name: str):
    incident.stage, incident.stage_at = name, time.time()


def escalate(session, device: Device, incident: Incident, reason: str):
    transition(session, device, State.ESCALATED, reason, incident)
    incident.failure, incident.outcome = reason, "escalated"
    stage(incident, "escalated")


def request_approval(session, device: Device, incident: Incident, plan: Plan, ttl: int):
    incident.plan = plan.model_dump(mode="json")
    incident.operation_id = None
    incident.approved_job = None
    stage(incident, "approval")
    approval = Approval(
        id=str(uuid4()),
        incident_id=incident.id,
        digest=plan.digest(),
        plan=incident.plan,
        expires_at=time.time() + ttl,
    )
    session.add(approval)
    transition(session, device, State.AWAITING_APPROVAL, "Human approval required", incident)
    record(
        session,
        "approval_requested",
        {
            "approval_id": approval.id,
            "plan": incident.plan,
            "digest": approval.digest,
            "expires_at": approval.expires_at,
            "risk": "HIGH_RISK",
        },
        device,
        incident,
    )


class Orchestrator:
    def __init__(self, settings: Settings, db, bridge=None, diagnostic=None):
        self.settings, self.db = settings, db
        self.bridge = bridge or SignedClient(
            settings.bridge_url,
            settings.bridge_key_id,
            settings.bridge_secret,
            settings.ca_file,
            settings.client_cert,
            settings.client_key,
        )
        self.diagnostic = diagnostic or DiagnosticAgent(settings)

    async def run(self):
        while True:
            with self.db() as session:
                ids = list(session.scalars(select(Device.id)))
            for device_id in ids:
                try:
                    await self.tick(device_id)
                except StaleDataError:
                    # Heartbeat or approval won the optimistic transaction; reload next tick.
                    continue
                except Exception:
                    log.exception("Orchestrator tick failed for %s", device_id)
            await asyncio.sleep(2)

    async def tick(self, device_id: str):
        with self.db() as session:
            device = session.get(Device, device_id)
            if not device:
                return
            incident = session.get(Incident, device.incident_id) if device.incident_id else None
            now = time.time()
            if not device.profile.get("qualified"):
                # Read-only bootstrap monitoring cannot start recovery operations.
                if (
                    device.last_seen
                    and now - device.last_seen > self.settings.heartbeat_interval * 3
                ):
                    transition(
                        session,
                        device,
                        State.DEGRADED,
                        "Qualification endpoint telemetry stale",
                    )
                    session.commit()
                return
            if not incident:
                target = heartbeat_state(
                    device.last_seen,
                    device.registered_at,
                    now,
                    self.settings.heartbeat_interval,
                    self.settings.unreachable_after,
                )
                if (
                    target == State.HEALTHY
                    and device.health
                    and not all(
                        device.health.get(x) is True
                        for x in ("required_services", "storage_writable")
                    )
                ):
                    target = State.DEGRADED
                if device.state == State.ESCALATED:
                    return
                transition(session, device, target, "Heartbeat age evaluated")
                if target == State.UNREACHABLE:
                    incident = Incident(
                        id=str(uuid4()),
                        device_id=device.id,
                        session_id=str(uuid4()),
                        old_boot_id=device.boot_id,
                        opened_at=now,
                        stage_at=now,
                    )
                    session.add(incident)
                    device.incident_id = incident.id
                    record(
                        session,
                        "incident_opened",
                        {"reason": "Heartbeat timeout"},
                        device,
                        incident,
                    )
                session.commit()
                return
            if incident.stage == "escalated":
                return
            try:
                await self.advance(session, device, incident, now)
            except (httpx.HTTPError, OSError) as exc:
                # Do not turn a network timeout into an OS diagnosis or repeat a new mutation.
                if now - incident.stage_at > 90 and incident.stage in (
                    "inspect",
                    "dispatch",
                    "finalize",
                ):
                    escalate(
                        session,
                        device,
                        incident,
                        f"Bridge communication unavailable: {type(exc).__name__}",
                    )
                elif now - incident.stage_at > 2400:
                    escalate(
                        session,
                        device,
                        incident,
                        "Recovery communication deadline exceeded",
                    )
            except ValueError as exc:
                escalate(session, device, incident, str(exc))
            session.commit()

    async def advance(self, session, device, incident, now):
        config = self.settings
        profile = Profile.model_validate(device.profile)
        if incident.stage == "inspect":
            observed = await self.bridge.request("GET", f"/v1/devices/{device.id}/state")
            record(session, "hypervisor_observed", observed, device, incident)
            incident.evidence = {"hypervisor": observed}
            incident.evidence_revision += 1
            if observed["hypervisor"].get("VMState") != "running":
                escalate(
                    session,
                    device,
                    incident,
                    "VM is not running; OS failure is not established",
                )
                return
            transition(
                session,
                device,
                State.OS_FAILURE,
                "Suspected guest outage; VM exists and runs",
                incident,
            )
            transition(
                session,
                device,
                State.DIAGNOSING,
                "Preliminary hypervisor diagnosis",
                incident,
            )
            plan = Plan(
                device_id=profile.device_id,
                incident_id=UUID(incident.id),
                session_id=UUID(incident.session_id),
                tool=Tool.BOOT,
                evidence_revision=incident.evidence_revision,
                explanation="Approve power-off if necessary and boot the qualified WinPE image for offline diagnosis.",
            )
            request_approval(session, device, incident, plan, config.approval_seconds)
        elif incident.stage == "approval":
            pending = session.scalar(
                select(Approval)
                .where(Approval.incident_id == incident.id, Approval.decision.is_(None))
                .order_by(Approval.expires_at.desc())
            )
            if pending and pending.expires_at < now:
                pending.decision = "expired"
                escalate(session, device, incident, "Approval expired")
        elif incident.stage == "dispatch":
            job = Job.model_validate(incident.approved_job)
            if device.last_seen and now - device.last_seen < config.unreachable_after:
                escalate(
                    session,
                    device,
                    incident,
                    "Endpoint returned before dispatch; recovery mutation cancelled",
                )
                return
            await self.bridge.request("POST", "/v1/jobs", job.model_dump(mode="json"))
            stage(incident, "boot_wait" if job.tool == Tool.BOOT else "repair_wait")
            transition(
                session,
                device,
                State.RECOVERY_BOOT if job.tool == Tool.BOOT else State.RECOVERING,
                "Approved operation accepted by bridge",
                incident,
            )
            record(
                session,
                "operation_dispatched",
                {"operation_id": str(job.operation_id), "tool": job.tool.value},
                device,
                incident,
            )
        elif incident.stage in ("boot_wait", "scan_wait", "repair_wait"):
            value = await self.bridge.request("GET", f"/v1/jobs/{incident.operation_id}")
            if value["status"] not in ("succeeded", "failed", "uncertain"):
                timeout = config.recovery_boot_timeout if incident.stage == "boot_wait" else 2400
                if now - incident.stage_at > timeout:
                    escalate(
                        session,
                        device,
                        incident,
                        "Operation timed out; result remains unknown",
                    )
                return
            for artifact in value.get("result", {}).get("output", {}).get("artifacts", []):
                await download(
                    self.bridge,
                    ArtifactStore(config.data_dir / "artifacts"),
                    device.id,
                    incident.session_id,
                    artifact["sha256"],
                )
            if value.get("result", {}).get("output", {}).get("artifacts"):
                record(
                    session,
                    "artifacts_collected",
                    {
                        "artifacts": value["result"]["output"]["artifacts"],
                        "session_id": incident.session_id,
                    },
                    device,
                    incident,
                )
            if value["status"] in ("failed", "uncertain"):
                record(session, "operation_result", value, device, incident)
                escalate(
                    session,
                    device,
                    incident,
                    f"Operation {value['status']}; manual reconciliation required",
                )
                return
            if incident.stage == "boot_wait":
                observed = await self.bridge.request("GET", f"/v1/devices/{device.id}/state")
                active = observed.get("session")
                if not active or active["id"] != incident.session_id or now - active["online"] > 30:
                    if now - incident.stage_at > config.recovery_boot_timeout:
                        escalate(
                            session,
                            device,
                            incident,
                            "WinPE agent did not authenticate before deadline",
                        )
                    return
                transition(
                    session,
                    device,
                    State.DIAGNOSING,
                    "Authenticated WinPE agent online",
                    incident,
                )
                job = Job(
                    operation_id=uuid4(),
                    device_id=profile.device_id,
                    session_id=UUID(incident.session_id),
                    tool=Tool.SCAN,
                )
                incident.operation_id = str(job.operation_id)
                incident.approved_job = job.model_dump(mode="json")
                stage(incident, "scan_dispatch")
            elif incident.stage == "scan_wait":
                scan = Scan.model_validate(value["result"]["output"]["scan"])
                if str(scan.device_id) != device.id or str(scan.session_id) != incident.session_id:
                    raise ValueError("Diagnostic evidence identity mismatch")
                incident.evidence = scan.model_dump(mode="json")
                incident.evidence_revision += 1
                record(session, "offline_diagnostics", incident.evidence, device, incident)
                stage(incident, "plan")
            else:
                record(session, "operation_result", value, device, incident)
                stage(incident, "finalize")
                transition(
                    session,
                    device,
                    State.REBOOTING,
                    "Repair tool completed; returning to Windows",
                    incident,
                )
        elif incident.stage == "scan_dispatch":
            await self.bridge.request("POST", "/v1/jobs", incident.approved_job)
            stage(incident, "scan_wait")
        elif incident.stage == "plan":
            scan = Scan.model_validate(incident.evidence)
            diagnosis = await self.diagnostic.diagnose(
                scan, profile, previous_incidents(session, device.profile, incident.id)
            )
            plan = make_plan(diagnosis, scan, profile, incident.id, incident.evidence_revision)
            record(
                session,
                "diagnosis",
                diagnosis.model_dump(mode="json"),
                device,
                incident,
            )
            request_approval(session, device, incident, plan, config.approval_seconds)
        elif incident.stage == "finalize":
            # Same operation reference, never a newly synthesized reboot grant.
            observed = await self.bridge.request(
                "POST", f"/v1/jobs/{incident.operation_id}/finalize", {}
            )
            record(session, "normal_boot_requested", observed, device, incident)
            incident.challenge = str(uuid4())
            incident.verify_started = time.time()
            incident.verify_count = 0
            stage(incident, "windows_wait")
        elif incident.stage == "windows_wait":
            if now - incident.stage_at > config.windows_boot_timeout:
                escalate(session, device, incident, "Windows boot or verification timed out")
