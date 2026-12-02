import json
import time
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from bridge.config import BridgeSettings
from bridge.main import create_app
from shared.contracts import ExecutionGrant, Job, Plan, Tool
from shared.security import grant_public_key, grant_signature, signed_headers


class HypervisorFixture:
    def __init__(self, profile):
        self.profile = profile
        self.boots = 0

    def discover(self):
        return [
            {"name": self.profile.name, "vm_id": str(self.profile.vm_id)},
            {"name": "Existing VM", "vm_id": str(uuid4())},
        ]

    def inspect(self, vm_id):
        return {"VMState": "running"}

    def boot_recovery(self, profile, local):
        self.boots += 1


def signed(client, method, target, value=None, key="controller", secret="c" * 32):
    body = json.dumps(value, separators=(",", ":")).encode() if value is not None else b""
    return client.request(
        method,
        target,
        content=body,
        headers=signed_headers(key, secret, method, target, body),
    )


def test_bridge_rejects_unsigned_mutations_and_out_of_scope_agent(tmp_path, profile):
    settings = BridgeSettings(
        data_dir=tmp_path,
        vboxmanage=Path("unused"),
        grant_public_key=grant_public_key("g" * 32),
        keys={
            "controller": {"secret": "c" * 32, "role": "controller"},
            "recovery": {
                "secret": "r" * 32,
                "role": "recovery",
                "device_id": str(profile.device_id),
            },
        },
        networks=["127.0.0.0/8"],
        devices=[{"profile": profile.model_dump(mode="json"), "local": {}}],
    )
    fixture = HypervisorFixture(profile)
    app = create_app(settings, fixture)
    with TestClient(app, base_url="https://bridge", client=("127.0.0.1", 123)) as client:
        data = signed(client, "GET", "/v1/discovery").json()
        assert len(data["vms"]) == 1
        job = Job(
            operation_id=uuid4(),
            device_id=profile.device_id,
            session_id=uuid4(),
            tool=Tool.BOOT,
        )
        assert signed(client, "POST", "/v1/jobs", job.model_dump(mode="json")).status_code == 409
        assert (
            signed(
                client,
                "GET",
                f"/v1/agent/{uuid4()}/session",
                key="recovery",
                secret="r" * 32,
            ).status_code
            == 403
        )
        plan = Plan(
            device_id=job.device_id,
            incident_id=uuid4(),
            session_id=job.session_id,
            tool=Tool.BOOT,
            explanation="Approved recovery boot",
            evidence_revision=1,
        )
        grant = ExecutionGrant(
            plan=plan,
            approval_id=uuid4(),
            expires_at=time.time() + 30,
            approved_by="human",
            signature="0" * 128,
        )
        grant.signature = grant_signature(grant, "g" * 32)
        job.grant = grant
        assert signed(client, "POST", "/v1/jobs", job.model_dump(mode="json")).status_code == 200
        assert signed(client, "POST", "/v1/jobs", job.model_dump(mode="json")).status_code == 200
        other = job.model_copy(update={"operation_id": uuid4()})
        assert signed(client, "POST", "/v1/jobs", other.model_dump(mode="json")).status_code == 409
        assert (
            signed(client, "POST", f"/v1/jobs/{job.operation_id}/finalize", {}).status_code == 409
        )


def test_snapshot_powered_off_reads_vbox_xml(tmp_path, monkeypatch):
    from bridge.hypervisor.virtualbox import VirtualBox

    off, live = uuid4(), uuid4()
    cfg = tmp_path / "vm.vbox"
    cfg.write_text(
        '<VirtualBox xmlns="http://www.virtualbox.org/"><Machine>'
        f'<Snapshot uuid="{{{off}}}" name="a"><Snapshots>'
        f'<Snapshot uuid="{{{live}}}" name="b" stateFile="x.sav"/>'
        "</Snapshots></Snapshot></Machine></VirtualBox>"
    )
    vbox = VirtualBox.__new__(VirtualBox)
    monkeypatch.setattr(vbox, "inspect", lambda vm_id: {"CfgFile": str(cfg)})
    assert vbox.snapshot_powered_off(uuid4(), off) is True
    assert vbox.snapshot_powered_off(uuid4(), live) is False
