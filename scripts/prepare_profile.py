import argparse
import hashlib
import json
from pathlib import Path
from uuid import UUID

from bridge.hypervisor.virtualbox import VirtualBox, hash_file
from scripts.configure_lab import write_json
from shared.contracts import Profile


def main():
    parser = argparse.ArgumentParser(
        description="Prepare an unqualified dedicated device profile from observed facts"
    )
    parser.add_argument("--lab", type=Path, default=Path("var/lab"))
    parser.add_argument("--receipt", type=Path, default=Path("var/demo-vm.json"))
    parser.add_argument("--guest-profile", type=Path, required=True)
    parser.add_argument("--recovery-iso", type=Path, required=True)
    parser.add_argument("--repair-wim", type=Path, required=True)
    parser.add_argument("--snapshot-id", type=UUID, required=True)
    parser.add_argument("--recovery-boot-order", type=Path, required=True)
    parser.add_argument("--windows-boot-order", type=Path, required=True)
    args = parser.parse_args()
    bridge = json.loads((args.lab / "bridge.json").read_text())
    receipt = json.loads(args.receipt.read_text(encoding="utf-8-sig"))
    endpoint = json.loads((args.lab / "endpoint.json").read_text())
    guest = json.loads(args.guest_profile.read_text(encoding="utf-8-sig"))
    vbox = VirtualBox(Path(bridge["vboxmanage"]))
    observed = vbox.inspect(UUID(receipt["vm_id"]))
    if observed.get("name") != "Resurrect-Demo-W11" or observed.get("firmware") not in (
        "EFI",
        "efi",
    ):
        raise SystemExit("Receipt does not match the dedicated UEFI demo VM")
    profile = Profile(
        device_id=endpoint["device_id"],
        vm_id=receipt["vm_id"],
        name=receipt["name"],
        **guest,
        baseline_snapshot=args.snapshot_id,
        qualified=False,
        recovery_media_sha256=hash_file(args.recovery_iso),
        repair_media_sha256=hash_file(args.repair_wim),
    )
    local = {
        "recovery_iso": str(args.recovery_iso.resolve()),
        "recovery_dvd": receipt["recovery_dvd"],
        "expected_disk_path": receipt["disk_path"],
        "repair_wim": str(args.repair_wim.resolve()),
        "recovery_boot_order": str(args.recovery_boot_order.resolve()),
        "recovery_boot_order_sha256": hash_file(args.recovery_boot_order),
        "windows_boot_order": str(args.windows_boot_order.resolve()),
        "windows_boot_order_sha256": hash_file(args.windows_boot_order),
        "expected_hypervisor": {
            key: observed[key]
            for key in ("firmware", "chipset", "nic1", "nictype1")
            if key in observed
        },
        "expected_root_disk_uuid": vbox.disk_root_uuid(observed["SATA-ImageUUID-0-0"]),
    }
    if not local["expected_root_disk_uuid"]:
        raise SystemExit("Cannot identify the SATA boot disk UUID")
    bridge["devices"] = [{"profile": profile.model_dump(mode="json"), "local": local}]
    bridge["qualification_mode"] = True
    write_json(args.lab / "bridge.json", bridge)
    write_json(
        args.lab / "qualification.json",
        {
            "device_id": endpoint["device_id"],
            "gates": {},
            "qualified": False,
            "profile_sha256": hashlib.sha256(profile.model_dump_json().encode()).hexdigest(),
        },
    )
    print("Prepared unqualified profile. Restart bridge; follow docs/qualification.md.")


if __name__ == "__main__":
    main()
