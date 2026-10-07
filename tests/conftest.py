from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from controller.api.session import password_hash
from controller.config import Settings
from controller.main import create_app
from shared.contracts import DiskIdentity, Profile


def pytest_configure(config):
    Path("var").mkdir(exist_ok=True)


@pytest.fixture
def profile():
    return Profile(
        device_id=uuid4(),
        vm_id=uuid4(),
        name="Resurrect Demo",
        disk=DiskIdentity(
            disk_guid=uuid4(),
            windows_partition_guid=uuid4(),
            efi_partition_guid=uuid4(),
        ),
        windows_build="10.0.26100.1000",
        edition="Professional",
        language="en-US",
        baseline_snapshot=uuid4(),
        baseline_boot_id="baseline-boot",
        recovery_media_sha256="a" * 64,
        repair_media_sha256="b" * 64,
        qualified=True,
    )


@pytest.fixture
def settings(tmp_path, profile):
    return Settings(
        data_dir=tmp_path,
        bridge_url="https://bridge:9443",
        bridge_key_id="controller",
        bridge_secret="b" * 32,
        grant_secret="g" * 32,
        session_secret="s" * 32,
        ca_file="unused",
        keys={
            "endpoint": {
                "secret": "e" * 32,
                "role": "endpoint",
                "device_id": str(profile.device_id),
            }
        },
        users={
            "operator": {
                "password_hash": password_hash("test-password"),
                "role": "operator",
            },
            "viewer": {
                "password_hash": password_hash("viewer-password"),
                "role": "viewer",
            },
        },
        networks=["127.0.0.0/8"],
        origin="https://controller",
    )


@pytest.fixture
def app(settings):
    return create_app(settings, orchestrator_enabled=False)


@pytest.fixture
def client(app):
    with TestClient(app, base_url="https://controller", client=("127.0.0.1", 40000)) as client:
        yield client


@pytest.fixture
def logged_in(client):
    response = client.post(
        "/api/session",
        json={"username": "operator", "password": "test-password"},
        headers={"Origin": "https://controller"},
    )
    assert response.status_code == 200
    return client
