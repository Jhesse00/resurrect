# Local preparation evidence

These observations were made on the Windows host on 2026-10-07. They do not establish Mac connectivity, WinPE boot, guest repair, or production readiness.

## Staged official prerequisites

Local path: `var/prerequisites/` (ignored by Git).

| Artifact | Version | SHA256 | Signature evidence |
| --- | --- | --- | --- |
| adksetup.exe | 10.1.26100.9457 | ac6a930fdb5c2980ba5fefe606d47edaafcf5f647b4337411500d158ea77300f | Valid, Microsoft Corporation |
| adkwinpesetup.exe | 10.1.26100.9457 | d4de67acc83de253ccc941dd0590808d83726bdd8ea768a374a7beaff7949d6a | Valid, Microsoft Corporation |
| python-3.12.10-embed-amd64.zip | 3.12.10 x64 | 4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3 | Extracted python.exe: Valid, Python Software Foundation |

Sources: [Microsoft ADK download page](https://learn.microsoft.com/en-us/windows-hardware/get-started/adk-install), [Python 3.12.10 release](https://www.python.org/downloads/release/python-31210/). The Python archive also matched the vendor's published checksum. The observed SHA256 values pin these local downloads; revalidate publisher signatures before running replacements.

Microsoft lists this ADK/WinPE pair for current supported x64 Windows releases. Review applicable [ADK servicing updates](https://learn.microsoft.com/en-us/windows-hardware/get-started/adk-servicing) and qualify the selected Windows image. Python 3.12.10 is the last upstream binary maintenance release; newer 3.12 security releases are source releases. Production release qualification must review the chosen runtime's patch status and rebuild/requalify a current 3.12 runtime when required. This packaging trial does not establish a production security sign-off.

## Embedded runtime trial

`var/prerequisites/runtime-packaging/runtime-packaging.json` records a successful execution of the actual isolated embedded interpreter with the pinned recovery dependencies. It exercises native Pydantic/cryptography imports, recovery module imports, contract serialization, Ed25519 signing/verification, an in-memory SQLite transaction, and TLS context construction. No hypervisor or offline disk mutation is performed.

Scope: `WINDOWS_HOST_PACKAGING_ONLY`. Python: 3.12.10 x64. Actual WinPE execution remains mandatory; a host result cannot satisfy the qualification collector.

## Required operator setup

The current shell is not elevated. Install the staged ADK executable as an administrator, choosing **Deployment Tools**, then install the staged WinPE add-on. Complete the vendor's installation flow and applicable servicing instructions. Installation is not silently assumed from a successful download.

Download the official Windows 11 x64 ISO using [setup.md](setup.md), and provide its full path and the Mac's LAN IPv4 address. The media found in Downloads were Windows 10, Windows Server evaluation, Linux and Proxmox images; they cannot substitute for the requested Windows 11 endpoint.

After installation, run `python -m scripts.preflight` with the repository's Python 3.12 environment, then build and qualify actual WinPE. The four original VirtualBox VMs remain outside the allowlist. No dedicated VM has yet been created.
