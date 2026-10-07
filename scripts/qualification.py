"""Operator-only initial lab bring-up. No qualification or fault API is exposed."""

import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

from bridge.config import BridgeSettings
from bridge.hypervisor.virtualbox import VirtualBox
from scripts.configure_lab import write_json
from shared.contracts import Job, Scan, Tool
from shared.ledger import Ledger


def validate_runtime_evidence(scan: Scan):
    identities = [finding for finding in scan.findings if finding.category == "identity"]
    if len(identities) != 1:
        raise ValueError("Expected one stable installation identity finding")
    runtime = identities[0].observed.get("recovery_runtime", {})
    if (
        runtime.get("scope") != "WINPE_RUNTIME"
        or not str(runtime.get("python", "")).startswith("3.12.")
        or runtime.get("architecture") != "x64"
        or not {"native_imports", "typed_contract", "ed25519", "sqlite_transaction", "tls_context"}
        <= set(runtime.get("checks", []))
    ):
        raise ValueError("Actual WinPE Python runtime evidence is missing or incompatible")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "collect", "return-windows", "record", "seal"])
    parser.add_argument("--lab", type=Path, default=Path("var/lab"))
    parser.add_argument(
        "--gate",
        choices=[
            "mac_https",
            "windows_heartbeat",
            "service_account",
            "trusted_servicing_source",
            "windows_return",
        ],
    )
    parser.add_argument("--artifact", type=Path)
    args = parser.parse_args()
    config = BridgeSettings.model_validate_json((args.lab / "bridge.json").read_text())
    manifest_path = args.lab / "qualification.json"
    manifest = json.loads(manifest_path.read_text())
    profile, local = config.entry(manifest["device_id"])
    vbox = VirtualBox(config.vboxmanage)
    if profile.name != "Resurrect-Demo-W11" or not config.qualification_mode:
        raise SystemExit("Qualification bootstrap is restricted to the unqualified dedicated lab")
    ledger = Ledger(config.data_dir / "bridge.sqlite")
    if args.action == "start":
        session_id = uuid4()
        ledger.open_session(str(profile.device_id), str(session_id))
        vbox.boot_recovery(profile, local)
        job = Job(
            operation_id=uuid4(),
            device_id=profile.device_id,
            session_id=session_id,
            tool=Tool.SCAN,
        )
        ledger.submit(job)
        manifest["scan_operation_id"] = str(job.operation_id)
        manifest["session_id"] = str(session_id)
        manifest["started_at"] = time.time()
    elif args.action == "collect":
        result = ledger.get(manifest["scan_operation_id"])
        active = ledger.session(str(profile.device_id))
        if (
            not result
            or result["status"] != "succeeded"
            or not active
            or active["online"] <= manifest["started_at"]
        ):
            raise SystemExit("Real WinPE agent scan has not succeeded")
        scan = Scan.model_validate(result["result"]["output"]["scan"])
        if not scan.compatible or scan.errors:
            raise SystemExit("Offline disk/tooling qualification failed; inspect bridge evidence")
        validate_runtime_evidence(scan)
        write_json(args.lab / "qualification-scan.json", result)
        manifest["gates"]["winpe_python_https_disk_scan"] = {
            "passed_at": time.time(),
            "artifact": "qualification-scan.json",
        }
    elif args.action == "return-windows":
        if "winpe_python_https_disk_scan" not in manifest["gates"]:
            raise SystemExit("Collect successful WinPE evidence before returning")
        vbox.boot_windows(profile, local)
        ledger.close_session(str(profile.device_id))
    elif args.action == "record":
        if not args.gate or not args.artifact or not args.artifact.is_file():
            raise SystemExit("A gate name and a real evidence artifact are mandatory")
        from bridge.hypervisor.virtualbox import hash_file

        manifest["gates"][args.gate] = {
            "passed_at": time.time(),
            "artifact": str(args.artifact.resolve()),
            "sha256": hash_file(args.artifact),
            "method": "operator-reviewed evidence",
        }
    else:
        required = {
            "mac_https",
            "windows_heartbeat",
            "service_account",
            "trusted_servicing_source",
            "windows_return",
            "winpe_python_https_disk_scan",
        }
        if required - manifest["gates"].keys():
            raise SystemExit(
                "Missing gates: " + ", ".join(sorted(required - manifest["gates"].keys()))
            )
        if ledger.session(str(profile.device_id)):
            raise SystemExit("Recovery session must be closed")
        if vbox.inspect(profile.vm_id).get("VMState") != "running":
            raise SystemExit("Windows return must be observed with the VM running")
        raw = json.loads((args.lab / "bridge.json").read_text())
        raw["devices"][0]["profile"]["qualified"] = True
        raw["qualification_mode"] = False
        raw["devices"][0]["local"]["qualification_manifest"] = str(manifest_path.resolve())
        write_json(args.lab / "bridge.json", raw)
        manifest["qualified"], manifest["sealed_at"] = True, time.time()
    write_json(manifest_path, manifest)
    ledger.db.close()
    print(
        f"Qualification action {args.action} recorded. No demo recovery success has been asserted."
    )


if __name__ == "__main__":
    main()
