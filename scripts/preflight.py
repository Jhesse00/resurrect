import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from bridge.hypervisor.virtualbox import default_executable


def main():
    vbox = default_executable()
    adk = Path(
        os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"),
        "Windows Kits/10/Assessment and Deployment Kit",
    )
    result = {
        "python": platform.python_version(),
        "python_312": sys.version_info[:2] == (3, 12),
        "virtualbox": vbox.exists(),
        "adk": (adk / "Deployment Tools").exists(),
        "winpe_addon": (adk / "Windows Preinstallation Environment").exists(),
        "node": shutil.which("node") is not None,
        "mac_integration": "NOT_RUN",
        "windows_recovery_acceptance": "NOT_RUN",
    }
    if vbox.exists():
        result["vbox_version"] = subprocess.check_output(
            [str(vbox), "--version"], text=True
        ).strip()
    print(json.dumps(result, indent=2))
    return (
        0
        if all(result[x] for x in ("python_312", "virtualbox", "adk", "winpe_addon", "node"))
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
