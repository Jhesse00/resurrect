import json
import time
from uuid import uuid4

from controller.agents.orchestrator import transition
from controller.db.models import Device, Incident
from shared.contracts import State
from shared.security import signed_headers


def send(client, profile, challenge, sequence, *, good=True, boot_id="new-boot-session"):
    payload = {
        "device_id": str(profile.device_id),
        "boot_id": boot_id,
        "sequence": sequence,
        "uptime_seconds": 50,
        "agent_version": "0.1",
        "health": {
            "required_services": True,
            "storage_writable": True,
            "system_integrity": good,
            "servicing_clear": True,
            "check_id": challenge,
            "checked_at": time.time(),
        },
    }
    body = json.dumps(payload).encode()
    return client.post(
        "/v1/heartbeats",
        content=body,
        headers=signed_headers("endpoint", "e" * 32, "POST", "/v1/heartbeats", body),
    )


def waiting(app, profile):
    challenge, incident_id = str(uuid4()), str(uuid4())
    with app.state.db() as session:
        device = Device(
            id=str(profile.device_id),
            profile=profile.model_dump(mode="json"),
            state=State.REBOOTING,
            boot_id="old-boot-session",
            sequence=1,
            incident_id=incident_id,
        )
        incident = Incident(
            id=incident_id,
            device_id=device.id,
            session_id=str(uuid4()),
            stage="windows_wait",
            old_boot_id=device.boot_id,
            challenge=challenge,
            verify_started=time.time() - 1,
        )
        session.add_all([device, incident])
        session.commit()
    return challenge, incident_id


def test_heartbeat_alone_cannot_close_incident(app, client, profile):
    challenge, incident_id = waiting(app, profile)
    for sequence in range(1, 8):
        assert send(client, profile, None, sequence).status_code == 200
    with app.state.db() as session:
        assert session.get(Incident, incident_id).closed_at is None
        assert session.get(Device, str(profile.device_id)).state == State.VERIFYING


def test_six_challenge_bound_checks_close_atomically(app, client, profile):
    challenge, incident_id = waiting(app, profile)
    for sequence in range(1, 6):
        assert send(client, profile, challenge, sequence).status_code == 200
    with app.state.db() as session:
        assert session.get(Incident, incident_id).closed_at is None
    assert send(client, profile, challenge, 6).status_code == 200
    with app.state.db() as session:
        assert session.get(Incident, incident_id).outcome == "verified_recovery"
        assert session.get(Incident, incident_id).closed_at is not None
        assert session.get(Device, str(profile.device_id)).state == State.HEALTHY
        assert session.get(Device, str(profile.device_id)).incident_id is None


def test_failed_integrity_escalates(app, client, profile):
    challenge, incident_id = waiting(app, profile)
    assert send(client, profile, challenge, 1, good=False).status_code == 200
    with app.state.db() as session:
        assert session.get(Device, str(profile.device_id)).state == State.ESCALATED
        assert session.get(Incident, incident_id).closed_at is None


def test_missing_challenge_breaks_consecutive_health_sequence(app, client, profile):
    challenge, incident_id = waiting(app, profile)
    for sequence in range(1, 4):
        assert send(client, profile, challenge, sequence).status_code == 200
    assert send(client, profile, None, 4).status_code == 200
    for sequence in range(5, 8):
        assert send(client, profile, challenge, sequence).status_code == 200
    with app.state.db() as session:
        assert session.get(Incident, incident_id).closed_at is None
        assert session.get(Incident, incident_id).verify_count == 3


def test_same_boot_cannot_qualify(app, client, profile):
    challenge, incident_id = waiting(app, profile)
    assert send(client, profile, challenge, 2, boot_id="old-boot-session").status_code == 200
    with app.state.db() as session:
        assert session.get(Device, str(profile.device_id)).state == State.ESCALATED


def test_forbidden_state_transition(app, profile):
    import pytest

    with app.state.db() as session:
        device = Device(
            id=str(profile.device_id),
            profile=profile.model_dump(mode="json"),
            state="RECOVERING",
        )
        with pytest.raises(ValueError):
            transition(session, device, State.HEALTHY, "Tool exit is not recovery verification")
