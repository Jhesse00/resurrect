import json
import time
from uuid import uuid4

import pytest
from fastapi import HTTPException

from shared.contracts import ExecutionGrant, Plan, Tool
from shared.security import (
    ReplayStore,
    grant_public_key,
    grant_signature,
    signed_headers,
    verify_grant,
)


def test_transport_signs_exact_body_and_rejects_replay(client, profile):
    body = json.dumps(
        {
            "device_id": str(profile.device_id),
            "boot_id": "boot-session-one",
            "sequence": 1,
            "uptime_seconds": 100,
            "agent_version": "0.1",
            "health": {"required_services": True, "storage_writable": True},
        }
    ).encode()
    headers = signed_headers("endpoint", "e" * 32, "POST", "/v1/heartbeats", body)
    # Authentication succeeds; unknown enrolled device returns a domain 404.
    assert client.post("/v1/heartbeats", content=body, headers=headers).status_code == 404
    assert client.post("/v1/heartbeats", content=body, headers=headers).status_code == 401


def test_body_tamper(client):
    headers = signed_headers("endpoint", "e" * 32, "POST", "/v1/heartbeats", b"{}")
    assert (
        client.post("/v1/heartbeats", content=b'{"different":true}', headers=headers).status_code
        == 401
    )


def test_replay_survives_restart(tmp_path):
    first = ReplayStore(tmp_path / "replay.sqlite")
    first.consume("key", "nonce")
    second = ReplayStore(tmp_path / "replay.sqlite")
    with pytest.raises(HTTPException):
        second.consume("key", "nonce")


def test_http_rejected(app):
    from fastapi.testclient import TestClient

    with TestClient(app, base_url="http://controller", client=("127.0.0.1", 123)) as client:
        assert client.get("/api/devices").status_code == 400


def test_origin_and_viewer_cannot_approve(client):
    assert (
        client.post(
            "/api/session",
            json={"username": "viewer", "password": "viewer-password"},
            headers={"Origin": "https://evil"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/session",
            json={"username": "viewer", "password": "viewer-password"},
            headers={"Origin": "https://controller"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/approvals/{uuid4()}/decision",
            json={"approve": True, "digest": "a" * 64},
            headers={"Origin": "https://controller"},
        ).status_code
        == 403
    )


def test_signed_grant_bound_to_exact_plan(profile):
    plan = Plan(
        device_id=profile.device_id,
        incident_id=uuid4(),
        session_id=uuid4(),
        tool=Tool.BCD,
        evidence_revision=1,
        explanation="Repair observed corruption",
    )
    grant = ExecutionGrant(
        plan=plan,
        approval_id=uuid4(),
        expires_at=time.time() + 100,
        approved_by="operator",
        signature="0" * 128,
    )
    grant.signature = grant_signature(grant, "g" * 32)
    verify_grant(grant, grant_public_key("g" * 32))
    grant.plan.evidence_revision += 1
    with pytest.raises(ValueError):
        verify_grant(grant, grant_public_key("g" * 32))


def test_dashboard_assets_never_bypass_endpoint_auth(settings, tmp_path):
    from fastapi.testclient import TestClient

    from controller.main import create_app

    (tmp_path / "index.html").write_text("dashboard")
    settings.dashboard_dir = tmp_path
    with TestClient(
        create_app(settings, orchestrator_enabled=False),
        base_url="https://controller",
        client=("127.0.0.1", 123),
    ) as client:
        assert client.get("/").status_code == 200
        assert client.post("/v1/heartbeats", json={}).status_code == 401
