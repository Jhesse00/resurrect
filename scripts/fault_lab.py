"""Intentional fault tools, available only through the local lab CLI, never the API."""

import argparse
import json
import os
import shutil
import time
from pathlib import Path
from uuid import uuid4

from bridge.config import BridgeSettings
from bridge.hypervisor.virtualbox import VirtualBox, hash_file, parse_info
from shared.contracts import Profile
from shared.ledger import Ledger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "inject", "return-windows"])
    parser.add_argument("--case", choices=["bcd", "system_file"])
    parser.add_argument("--lab", type=Path, default=Path("var/lab"))
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--output", type=Path, default=Path("var/fault-manifest.json"))
    args = parser.parse_args()
    if args.action == "inject":
        if (
            os.environ.get("SystemDrive", "").upper() != "X:"
            or not Path("X:/Windows/System32/wpeutil.exe").exists()
        ):
            raise SystemExit("Fault injection is restricted to WinPE on the dedicated lab VM")
        if not args.manifest:
            raise SystemExit("Snapshot-backed fault manifest is mandatory")
        manifest = json.loads(args.manifest.read_text())
        profile = Profile.model_validate(manifest["profile"])
        if profile.name != "Resurrect-Demo-W11" or not profile.qualified:
            raise SystemExit("Only the qualified dedicated VM is eligible")
        if manifest["snapshot_id"] != str(profile.baseline_snapshot) or not manifest.get(
            "snapshot_powered_off"
        ):
            raise SystemExit("Qualified powered-off snapshot proof missing")
        from recovery_agent.disk import OfflineDisk

        disk = OfflineDisk(profile).inspect()
        if manifest["case"] == "bcd":
            target = Path(disk["efi_root"]) / "EFI/Microsoft/Boot/BCD"
        elif manifest["case"] == "system_file":
            target = Path(disk["windows_root"]) / "Windows/System32/winload.efi"
        else:
            raise SystemExit(
                "No qualified update fault recipe is available; do not mislabel another fault"
            )
        if not target.is_file():
            raise SystemExit("Healthy pre-fault target is missing")
        original_hash = hash_file(target)
        backup = target.with_name(target.name + ".resurrect-lab-backup")
        if backup.exists():
            raise SystemExit(
                "Previous lab backup exists; restore baseline before injecting another fault"
            )
        shutil.copy2(target, backup)
        if manifest["case"] == "bcd":
            target.write_bytes(b"RESURRECT CONTROLLED BCD CORRUPTION\0")
        else:
            with target.open("r+b") as stream:
                stream.write(b"\0" * 4096)
        proof = {
            "case": manifest["case"],
            "device_id": str(profile.device_id),
            "vm_id": str(profile.vm_id),
            "snapshot_id": manifest["snapshot_id"],
            "target": str(target),
            "original_sha256": original_hash,
            "damaged_sha256": hash_file(target),
            "injected_at": time.time(),
        }
        (args.manifest.parent / "fault-proof.json").write_text(json.dumps(proof, indent=2))
        print("Real offline fault injected. Preserve fault-proof.json before leaving WinPE.")
        return
    config = BridgeSettings.model_validate_json((args.lab / "bridge.json").read_text())
    if len(config.devices) != 1:
        raise SystemExit("Exactly one allowlisted demo VM required")
    profile, local = config.entry(config.devices[0]["profile"]["device_id"])
    if profile.name != "Resurrect-Demo-W11" or not profile.qualified:
        raise SystemExit("Lab qualification has not passed")
    vbox = VirtualBox(config.vboxmanage)
    vbox.validate_vm(profile, local)
    ledger = Ledger(config.data_dir / "bridge.sqlite")
    if args.action == "prepare":
        if args.case is None:
            raise SystemExit("Select a supported fault case")
        snapshot = parse_info(
            vbox.run(
                "snapshot",
                str(profile.vm_id),
                "showvminfo",
                str(profile.baseline_snapshot),
                "--machinereadable",
            )
        )
        if snapshot.get("VMState") != "poweroff":
            raise SystemExit("Baseline snapshot is not powered off")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(
                {
                    "profile": profile.model_dump(mode="json"),
                    "case": args.case,
                    "snapshot_id": str(profile.baseline_snapshot),
                    "snapshot_powered_off": True,
                    "prepared_at": time.time(),
                },
                indent=2,
            )
        )
        ledger.open_session(str(profile.device_id), str(uuid4()))
        vbox.boot_recovery(profile, local)
        print(
            "WinPE boot requested for operator-only fault injection. Copy the manifest to WinPE and run inject locally."
        )
    else:
        vbox.boot_windows(profile, local)
        ledger.close_session(str(profile.device_id))
        print("Damaged VM boot requested. The controller must detect and diagnose independently.")
    ledger.db.close()


if __name__ == "__main__":
    main()
