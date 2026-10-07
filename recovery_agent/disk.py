import json
import os
import subprocess
from pathlib import Path

from shared.contracts import Profile


class OfflineDisk:
    def __init__(self, profile: Profile):
        self.profile = profile

    def inspect(self) -> dict:
        if (
            os.environ.get("SystemDrive", "").upper() != "X:"
            or not Path("X:/Windows/System32/wpeutil.exe").exists()
        ):
            raise ValueError("Offline disk tools may run only inside WinPE")
        script = Path(__file__).with_name("inspect_disk.ps1")
        process = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-DiskGuid",
                str(self.profile.disk.disk_guid),
                "-WindowsPartitionGuid",
                str(self.profile.disk.windows_partition_guid),
                "-EfiPartitionGuid",
                str(self.profile.disk.efi_partition_guid),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            shell=False,
        )
        if process.returncode:
            raise ValueError("Offline disk identification failed: " + process.stderr[-2000:])
        observed = json.loads(process.stdout)
        if observed["windows_root"] not in [f"{x}:\\" for x in "CDEFGHIJKLMNOPQRSTUVWYZ"]:
            raise ValueError("Unexpected Windows mount path")
        if observed["efi_root"] not in [f"{x}:\\" for x in "CDEFGHIJKLMNOPQRSTUVWYZ"]:
            raise ValueError("Unexpected EFI mount path")
        if observed["encrypted"] or observed["windows_installations"] != 1:
            raise ValueError("Encrypted or ambiguous offline installation")
        return observed
