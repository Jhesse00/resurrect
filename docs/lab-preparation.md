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

An official `/quiet /layout` download was also attempted without elevation. The ADK reached payload acquisition but failed while fetching `Toolkit Documentation-x86_en-us.msi`; its log reports `HttpSendRequest` failure and an unsuccessful terminal result. The process exited, and the partial `adk-layout/` contains only the bootstrap installer. A complete WinPE layout was not produced, and no corresponding live downloader was found. These directories are not usable offline installation packages. The additional WinPE download command was rejected by automatic approval review with only `blocked by policy`, and was not executed. The already staged, signature-verified installers remain available for operator setup. SDK installation and real WinPE qualification remain pending.

The Windows 11 x64 ISO has now been obtained directly from Microsoft's official download flow; another ISO download is not needed. The Mac's LAN IPv4 address and local model configuration are still required.

After ADK installation, run `python -m scripts.preflight` with the repository's Python 3.12 environment, then build and qualify actual WinPE. The four original VirtualBox VMs remain outside the allowlist.

## Genuine Windows media and dedicated VM

The local ISO is `var/media/Windows11_Client_x64_en-us_26300_9457.iso` (9,047,330,816 bytes). Its SHA256 is `bd4307df32bc8af33b39ccecb1174aeb345386630f89a2b86c7a4e36b55ea650`, matching Microsoft's published English x64 hash on the [official download page](https://www.microsoft.com/en-us/software-download/windows11). `windows11-source.json` records the source and verification time.

VirtualBox identified it as Windows 11 x64 10.0.26300.9457, en-US, with Windows 11 Pro at image index 6. The copied repair source is `var/media/windows11-repair.wim` (8,155,984,950 bytes), SHA256 `b534f0053accb9b919e7a54dd8af953e6b80bfbd85b79118ec362145890ba004`. This is the media's genuine multi-edition WIM; select index 6 for this Pro installation. DISM inspection on this host returned error 740 (elevation required), so actual servicing compatibility remains unqualified. The read-only host ISO mount used for copying was detached afterwards.

VM `Resurrect-Demo-W11`, UUID `b85d0abe-ff97-4dfc-82f2-60445605444d`, now exists. Observed configuration: EFI, Secure Boot enabled, TPM v2_0, 6 GB RAM, two CPUs, NAT, and a new 80 GB SATA virtual disk. `var/demo-vm.json` is the provisioning receipt. The provisioner refuses an existing VM, directory, or receipt and validates Windows 11 media before creation.

Unattended Pro installation was initiated using VirtualBox's installed implementation and Guest Additions. Its state is **installation started, completion unverified**. The generated local guest account is `resurrectlab`; its password and auxiliary installation files are stored in the access-restricted ignored `var/provision/` directory. Logs are redacted. Do not rerun unattended preparation after an uncertain result; inspect the live VM and `installation.json` first. No baseline snapshot or normal agent telemetry has yet been qualified.
