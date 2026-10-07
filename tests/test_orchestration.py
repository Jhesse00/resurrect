"""Contract integration tests; these do not count as real VM acceptance runs."""

import base64
import hashlib
import time
from uuid import uuid4

from sqlalchemy import select

from controller.agents.orchestrator import Orchestrator
from controller.db.models import Approval, Device, Event, Incident
from shared.artifacts import ArtifactStore
from shared.contracts import Diagnosis, Finding, Job, Scan, State, Tool
from tests.test_verification import send


class BridgeFixture:
    def __init__(self, profile):
        self.profile = profile
        self.jobs = {}
        self.session = None
        self.calls = []

    async def request(self, method, target, value=None):
        self.calls.append((method, target, value))
        if target.endswith("/state"):
            return {"hypervisor": {"VMState": "running"}, "session": self.session}
        if target == "/v1/jobs":
            job = Job.model_validate(value)
            if str(job.operation_id) not in self.jobs:
                output = {}
                if job.tool == Tool.BOOT:
                    self.session = {"id": str(job.session_id), "online": time.time()}
                if job.tool == Tool.SCAN:
                    finding = Finding(
                        id=uuid4(),
                        category="bcd",
                        observed={"invalid": True},
                        collected_at=time.time(),
                        collector="fixture",
                    )
                    scan = Scan(
                        device_id=job.device_id,
                        session_id=job.session_id,
                        compatible=True,
                        findings=[finding],
                    )
                    output = {"scan": scan.model_dump(mode="json")}
                self.jobs[str(job.operation_id)] = {
                    "job": value,
                    "status": "succeeded",
                    "result": {"output": output},
                }
            return self.jobs[str(job.operation_id)]
        if target.endswith("/finalize"):
            self.session = None
            return {"status": "boot_requested"}
        if target.startswith("/v1/jobs/"):
            return self.jobs[target.split("/")[-1]]
        raise AssertionError(target)


class ModelFixture:
    async def diagnose(self, scan, profile, history):
        return Diagnosis(
            diagnosis="boot_configuration_corruption",
            confidence=0.9,
            evidence_ids=[scan.findings[0].id],
            playbook="repair_bcd",
            explanation="Observed invalid BCD",
        )


def outage(app, profile):
    with app.state.db() as session:
        device = Device(
            id=str(profile.device_id),
            profile=profile.model_dump(mode="json"),
            state="HEALTHY",
            last_seen=time.time() - 100,
            boot_id="old-boot-session",
            sequence=1,
        )
        session.add(device)
        session.commit()


def approve(app, client):
    with app.state.db() as session:
        approval = session.scalar(select(Approval).where(Approval.decision.is_(None)))
        value = (approval.id, approval.digest)
    response = client.post(
        f"/api/approvals/{value[0]}/decision",
        json={"approve": True, "digest": value[1]},
        headers={"Origin": "https://controller"},
    )
    assert response.status_code == 200, response.text
    return value


async def test_complete_contract_flow_requires_two_approvals(app, settings, logged_in, profile):
    outage(app, profile)
    fixture = BridgeFixture(profile)
    worker = Orchestrator(settings, app.state.db, bridge=fixture, diagnostic=ModelFixture())
    await worker.tick(str(profile.device_id))  # outage opens incident
    await worker.tick(str(profile.device_id))  # inspection asks recovery boot approval
    with app.state.db() as session:
        assert session.get(Device, str(profile.device_id)).state == State.AWAITING_APPROVAL
    assert not fixture.jobs
    approve(app, logged_in)
    for _ in range(5):
        await worker.tick(str(profile.device_id))
    with app.state.db() as session:
        device = session.get(Device, str(profile.device_id))
        assert device.state == State.AWAITING_APPROVAL
        assert session.get(Incident, device.incident_id).plan["tool"] == "repair_bcd"
    assert all(x["job"]["tool"] != "repair_bcd" for x in fixture.jobs.values())
    approve(app, logged_in)
    for _ in range(3):
        await worker.tick(str(profile.device_id))
    with app.state.db() as session:
        device = session.get(Device, str(profile.device_id))
        incident = session.get(Incident, device.incident_id)
        challenge, incident_id = incident.challenge, incident.id
        assert device.state == State.REBOOTING
        assert incident.closed_at is None
    for sequence in range(1, 7):
        assert send(logged_in, profile, challenge, sequence).status_code == 200
    with app.state.db() as session:
        assert session.get(Incident, incident_id).outcome == "verified_recovery"
        assert session.get(Device, str(profile.device_id)).state == State.HEALTHY
        transitions = [
            x.payload["to"]
            for x in session.scalars(
                select(Event).where(Event.kind == "state_transition").order_by(Event.id)
            )
        ]
        assert transitions.count("AWAITING_APPROVAL") == 2
        assert transitions[-2:] == ["VERIFYING", "HEALTHY"]


async def test_stale_digest_denied_and_approval_cannot_be_reused(app, settings, logged_in, profile):
    outage(app, profile)
    worker = Orchestrator(settings, app.state.db, bridge=BridgeFixture(profile))
    await worker.tick(str(profile.device_id))
    await worker.tick(str(profile.device_id))
    with app.state.db() as session:
        approval = session.scalar(select(Approval))
        approval_id = approval.id
    response = logged_in.post(
        f"/api/approvals/{approval_id}/decision",
        json={"approve": True, "digest": "0" * 64},
        headers={"Origin": "https://controller"},
    )
    assert response.status_code == 409
    approval_id, digest = approve(app, logged_in)
    assert (
        logged_in.post(
            f"/api/approvals/{approval_id}/decision",
            json={"approve": True, "digest": digest},
            headers={"Origin": "https://controller"},
        ).status_code
        == 409
    )


async def test_expired_approval_escalates(app, settings, logged_in, profile):
    outage(app, profile)
    worker = Orchestrator(settings, app.state.db, bridge=BridgeFixture(profile))
    await worker.tick(str(profile.device_id))
    await worker.tick(str(profile.device_id))
    with app.state.db() as session:
        approval = session.scalar(select(Approval))
        approval.expires_at = time.time() - 1
        session.commit()
    await worker.tick(str(profile.device_id))
    with app.state.db() as session:
        assert session.get(Device, str(profile.device_id)).state == State.ESCALATED


async def test_uncertain_repair_logs_are_collected_before_escalation(app, settings, profile):
    outage(app, profile)
    content = b"DISM partial output; process timed out"
    digest = hashlib.sha256(content).hexdigest()
    operation_id, session_id, incident_id = uuid4(), uuid4(), uuid4()
    with app.state.db() as session:
        device = session.get(Device, str(profile.device_id))
        device.state, device.incident_id = State.RECOVERING.value, str(incident_id)
        session.add(
            Incident(
                id=str(incident_id),
                device_id=device.id,
                session_id=str(session_id),
                old_boot_id=device.boot_id,
                stage="repair_wait",
                stage_at=time.time(),
                operation_id=str(operation_id),
                opened_at=time.time(),
            )
        )
        session.commit()

    class FailedBridge:
        async def request(self, method, target, value=None):
            if target == f"/v1/jobs/{operation_id}":
                return {
                    "status": "uncertain",
                    "result": {
                        "output": {"artifacts": [{"sha256": digest, "name": digest + ".artifact"}]}
                    },
                }
            assert target == f"/v1/artifacts/{profile.device_id}/{session_id}/{digest}/0"
            return {"chunks": 1, "content": base64.b64encode(content).decode()}

    worker = Orchestrator(settings, app.state.db, bridge=FailedBridge())
    await worker.tick(str(profile.device_id))
    stored = ArtifactStore(settings.data_dir / "artifacts")
    assert stored.path(str(profile.device_id), str(session_id), digest).read_bytes() == content
    with app.state.db() as session:
        assert session.get(Device, str(profile.device_id)).state == State.ESCALATED
        kinds = list(session.scalars(select(Event.kind).order_by(Event.id)))
        assert kinds.index("artifacts_collected") < kinds.index("operation_result")
