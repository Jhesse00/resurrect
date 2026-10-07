"""Read-only lab guard test; never creates, starts, or repairs a VM."""

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from bridge.hypervisor.virtualbox import VirtualBox


@pytest.mark.integration
def test_existing_dedicated_vm_and_receipt_are_never_overwritten():
    executable = Path("C:/Program Files/Oracle/VirtualBox/VBoxManage.exe")
    shell = shutil.which("pwsh")
    receipt = Path("var/demo-vm.json")
    image = Path("var/media/Windows11_Client_x64_en-us_26300_9457.iso")
    if not executable.exists() or not shell or not receipt.exists() or not image.exists():
        pytest.skip("Real provisioned Windows lab is not available")
    vbox = VirtualBox(executable)
    before = vbox.discover()
    if not any(vm["name"] == "Resurrect-Demo-W11" for vm in before):
        pytest.skip("This guard test requires the already registered dedicated VM")
    receipt_hash = hashlib.sha256(receipt.read_bytes()).hexdigest()
    result = subprocess.run(
        [
            shell,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            "scripts/create_demo_vm.ps1",
            "-WindowsIso",
            str(image.resolve()),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
    )
    assert result.returncode != 0
    assert "refusing to overwrite" in result.stderr.lower()
    assert vbox.discover() == before
    assert hashlib.sha256(receipt.read_bytes()).hexdigest() == receipt_hash
