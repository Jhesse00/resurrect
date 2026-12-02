import hashlib
import os
import re
import subprocess
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree


def default_executable() -> Path:
    # VirtualBox's MSI sets VBOX_MSI_INSTALL_PATH; it follows a relocated Program Files.
    root = os.environ.get("VBOX_MSI_INSTALL_PATH") or Path(
        os.environ.get("ProgramFiles", "C:/Program Files"), "Oracle", "VirtualBox"
    )
    return Path(root, "VBoxManage.exe")


def hash_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def parse_info(text: str) -> dict[str, str]:
    result = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([^=]+)=(.*)", line)
        if match:
            result[match[1].strip('"')] = match[2].strip('"')
    return result


class VirtualBox:
    def __init__(self, executable: Path):
        self.executable = executable.resolve(strict=True)

    def run(self, *args: str, timeout=60) -> str:
        result = subprocess.run(
            [str(self.executable), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            raise RuntimeError(
                f"VBoxManage {args[0]} failed ({result.returncode}): {result.stderr[-2000:]}"
            )
        return result.stdout

    def discover(self):
        rows = []
        for line in self.run("list", "vms").splitlines():
            match = re.fullmatch(r'"(.*)" \{([0-9a-f-]+)\}', line)
            if match:
                rows.append({"name": match[1], "vm_id": str(UUID(match[2]))})
        return rows

    def inspect(self, vm_id: UUID):
        return parse_info(self.run("showvminfo", str(vm_id), "--machinereadable"))

    def disk_root_uuid(self, current_uuid: str):
        for _ in range(64):
            output = self.run("showmediuminfo", "disk", str(UUID(current_uuid)))
            info = dict(re.findall(r"^([^:\r\n]+):\s*(.*?)\s*$", output, re.MULTILINE))
            parent = info.get("Parent UUID", "base")
            if parent in ("base", "00000000-0000-0000-0000-000000000000"):
                return str(UUID(info["UUID"]))
            current_uuid = parent
        raise ValueError("Unexpected disk differencing chain")

    def validate_vm(self, profile, local: dict):
        observed = self.inspect(profile.vm_id)
        for key, value in local["expected_hypervisor"].items():
            if observed.get(key) != value:
                raise ValueError(f"VM configuration changed: {key}")
        current_disk = observed.get("SATA-ImageUUID-0-0")
        if (
            not current_disk
            or self.disk_root_uuid(current_disk) != local["expected_root_disk_uuid"]
        ):
            raise ValueError("VM system disk identity changed")
        return observed

    def snapshot_powered_off(self, vm_id: UUID, snapshot_id: UUID) -> bool:
        # VirtualBox 7.2 rejects `snapshot showvminfo --machinereadable`; read the .vbox XML.
        # An online (live) snapshot carries a stateFile attribute; a powered-off one does not.
        cfg = self.inspect(vm_id).get("CfgFile", "").replace("\\\\", "\\")
        for node in ElementTree.parse(cfg).iter():
            if node.tag.endswith("Snapshot") and node.get("uuid", "").strip("{}") == str(snapshot_id):
                return "stateFile" not in node.attrib
        raise ValueError("Baseline snapshot not found")

    def stop(self, vm_id: UUID):
        state = self.inspect(vm_id).get("VMState")
        if state == "running":
            self.run("controlvm", str(vm_id), "poweroff")
        elif state != "poweroff":
            raise ValueError(f"Unsupported VM state: {state}; no implicit saved-state discard")

    def check_media(self, path: str, expected: str):
        media = Path(path).resolve(strict=True)
        if hash_file(media) != expected:
            raise ValueError("Recovery media hash mismatch")
        return media

    def attach(self, vm_id: UUID, slot: dict, path: Path | None):
        self.run(
            "storageattach",
            str(vm_id),
            "--storagectl",
            slot["controller"],
            "--port",
            str(slot["port"]),
            "--device",
            str(slot["device"]),
            "--type",
            "dvddrive",
            "--medium",
            str(path) if path else "none",
        )

    def boot_recovery(self, profile, local: dict):
        self.validate_vm(profile, local)
        iso = self.check_media(local["recovery_iso"], profile.recovery_media_sha256)
        # The optical UEFI path must be proved by lab qualification; no BIOS boot-order assumption.
        self.stop(profile.vm_id)
        self.attach(profile.vm_id, local["recovery_dvd"], iso)
        self.set_boot_order(profile.vm_id, local, "recovery")
        self.run("startvm", str(profile.vm_id), "--type", "headless")

    def boot_windows(self, profile, local: dict):
        self.validate_vm(profile, local)
        self.stop(profile.vm_id)
        self.attach(profile.vm_id, local["recovery_dvd"], None)
        self.set_boot_order(profile.vm_id, local, "windows")
        self.run("startvm", str(profile.vm_id), "--type", "headless")

    def set_boot_order(self, vm_id: UUID, local: dict, mode: str):
        # UEFI BootOrder is not the legacy BIOS --boot1 setting. These binary values
        # must be exported and proved against the dedicated VM during qualification.
        order = self.check_media(local[f"{mode}_boot_order"], local[f"{mode}_boot_order_sha256"])
        data = order.read_bytes()
        if not data or len(data) % 2 or len(data) > 64:
            raise ValueError("Invalid qualified UEFI BootOrder")
        self.run(
            "modifynvram",
            str(vm_id),
            "changevar",
            "--name=BootOrder",
            f"--filename={order}",
        )

    def restore(self, profile, local: dict, snapshot_id: UUID):
        self.validate_vm(profile, local)
        if snapshot_id != profile.baseline_snapshot:
            raise ValueError("Snapshot is not the qualified baseline")
        if not self.snapshot_powered_off(profile.vm_id, snapshot_id):
            raise ValueError("Snapshot baseline must be powered off before restoration")
        self.stop(profile.vm_id)
        self.run("snapshot", str(profile.vm_id), "restore", str(snapshot_id), timeout=300)
        # The baseline is powered off; never resume a captured live guest session.
        if self.inspect(profile.vm_id).get("VMState") != "poweroff":
            raise ValueError("Baseline snapshot must be powered off")
