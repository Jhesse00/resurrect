import asyncio
import hashlib

import httpx
import pytest

from scripts.acceptance import export_artifacts, observe_incident


@pytest.mark.parametrize("outcome", ["verified_recovery", "escalated"])
def test_observation_reads_requested_incident_without_recent_list(outcome):
    requested = []

    def handler(request):
        requested.append(request.url.path)
        return httpx.Response(
            200,
            json={"incident": {"id": "older-incident", "closed_at": 123, "outcome": outcome}},
        )

    async def run():
        async with httpx.AsyncClient(
            base_url="https://controller", transport=httpx.MockTransport(handler)
        ) as client:
            return await observe_incident(client, "older-incident", timeout=10)

    bundle, terminal = asyncio.run(run())
    assert terminal
    assert bundle["incident"]["outcome"] == outcome
    assert requested == ["/api/incidents/older-incident"]


def test_observation_timeout_retains_incomplete_incident():
    async def run():
        async with httpx.AsyncClient(
            base_url="https://controller",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"incident": {"id": "id", "closed_at": None, "outcome": None}}
                )
            ),
        ) as client:
            return await observe_incident(client, "id", timeout=0)

    bundle, terminal = asyncio.run(run())
    assert not terminal
    assert bundle["incident"]["closed_at"] is None


def test_observation_rejects_mismatched_incident():
    async def run():
        async with httpx.AsyncClient(
            base_url="https://controller",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"incident": {"id": "other"}})
            ),
        ) as client:
            return await observe_incident(client, "id", timeout=0)

    with pytest.raises(ValueError, match="different incident"):
        asyncio.run(run())


def events(*digests):
    return [
        {
            "kind": "artifacts_collected",
            "payload": {"artifacts": [{"sha256": digest} for digest in digests]},
        }
    ]


def test_export_downloads_and_verifies_each_log_once(tmp_path):
    content = b"Actual tool stdout and exit status\n"
    digest = hashlib.sha256(content).hexdigest()
    paths = []

    def handler(request):
        paths.append(request.url.path)
        return httpx.Response(200, content=content)

    async def run():
        async with httpx.AsyncClient(
            base_url="https://controller", transport=httpx.MockTransport(handler)
        ) as client:
            return await export_artifacts(client, "incident", events(digest, digest), tmp_path)

    result = asyncio.run(run())
    assert result == [{"sha256": digest, "bytes": len(content), "verified": True}]
    assert paths == [f"/api/incidents/incident/artifacts/{digest}"]
    assert (tmp_path / "artifacts" / f"{digest}.log").read_bytes() == content


@pytest.mark.parametrize("mode", ["corrupted", "missing", "oversized"])
def test_failed_log_is_recorded_without_retaining_unverified_bytes(tmp_path, monkeypatch, mode):
    content = b"trusted log"
    digest = hashlib.sha256(content).hexdigest()
    if mode == "oversized":
        monkeypatch.setattr("scripts.acceptance.MAX_SIZE", len(content) - 1)

    def handler(request):
        if mode == "missing":
            return httpx.Response(404)
        return httpx.Response(200, content=b"changed log" if mode == "corrupted" else content)

    async def run():
        async with httpx.AsyncClient(
            base_url="https://controller", transport=httpx.MockTransport(handler)
        ) as client:
            return await export_artifacts(client, "incident", events(digest), tmp_path)

    result = asyncio.run(run())
    assert result[0]["verified"] is False
    assert result[0]["sha256"] == digest
    assert list((tmp_path / "artifacts").iterdir()) == []


def test_export_rejects_artifact_path_instead_of_digest(tmp_path):
    with pytest.raises(ValueError, match="digest"):
        asyncio.run(export_artifacts(None, "incident", events("../private.key"), tmp_path))
    assert not (tmp_path / "artifacts").exists()
