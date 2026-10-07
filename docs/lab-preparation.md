# Local preparation evidence

These observations were made in the Windows lab on 2026-10-07. Stock WinPE boot and its embedded Python runtime have been observed. Mac connectivity, full recovery-image qualification, guest repair, and production readiness remain unproven.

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

The initial scope was `WINDOWS_HOST_PACKAGING_ONLY`. Python: 3.12.10 x64. A subsequent credential-free stock WinPE image passed the actual probe with scope `WINPE_RUNTIME` in the dedicated VM. Its screenshot is `var/provision/winpe-probe-screen.png`; the JSON was preserved on the identity-checked guest disk under `C:\ResurrectQualification\runtime-probe.json`. A host result cannot satisfy the qualification collector, and the diagnostic image does not replace full recovery-agent qualification.

## Required operator setup

Deployment Tools and the separate WinPE add-on were installed through the staged Microsoft installers with elevation. Preflight confirms both are present. New installations still require the vendor's setup flow and applicable servicing instructions; a download alone does not prove installation.

An official `/quiet /layout` download was also attempted without elevation. The ADK reached payload acquisition but failed while fetching `Toolkit Documentation-x86_en-us.msi`; its log reports `HttpSendRequest` failure and an unsuccessful terminal result. The process exited, and the partial `adk-layout/` contains only the bootstrap installer. A complete WinPE layout was not produced, and no corresponding live downloader was found. These directories are not usable offline installation packages. The additional WinPE download command was rejected by automatic approval review with only `blocked by policy`, and was not executed. The already staged, signature-verified installers remain available for operator setup. SDK installation and real WinPE qualification remain pending.

The Windows 11 x64 ISO has been obtained directly from Microsoft's official download flow; another ISO download is not needed. The supplied Mac address is `192.168.4.42`. Local DeepSeek configuration passed a real JSON-object handshake; deployment and evidence-backed diagnosis remain pending.

After ADK installation, run `python -m scripts.preflight` with the repository's Python 3.12 environment, then build and qualify actual WinPE. The four original VirtualBox VMs remain outside the allowlist.

## Genuine Windows media and dedicated VM

The local ISO is `var/media/Windows11_Client_x64_en-us_26300_9457.iso` (9,047,330,816 bytes). Its SHA256 is `bd4307df32bc8af33b39ccecb1174aeb345386630f89a2b86c7a4e36b55ea650`, matching Microsoft's published English x64 hash on the [official download page](https://www.microsoft.com/en-us/software-download/windows11). `windows11-source.json` records the source and verification time.

VirtualBox identified it as Windows 11 x64 10.0.26300.9457, en-US, with Windows 11 Pro at image index 6. The copied repair source is `var/media/windows11-repair.wim` (8,155,984,950 bytes), SHA256 `b534f0053accb9b919e7a54dd8af953e6b80bfbd85b79118ec362145890ba004`. This is the media's genuine multi-edition WIM; select index 6 for this Pro installation. DISM inspection on this host returned error 740 (elevation required), so actual servicing compatibility remains unqualified. The read-only host ISO mount used for copying was detached afterwards.

VM `Resurrect-Demo-W11`, UUID `b85d0abe-ff97-4dfc-82f2-60445605444d`, now exists. Observed configuration: EFI, Secure Boot enabled, TPM v2_0, 6 GB RAM, two CPUs, NAT, and a new 80 GB SATA virtual disk. `var/demo-vm.json` is the provisioning receipt. The provisioner refuses an existing VM, directory, or receipt and validates Windows 11 media before creation.

Unattended Pro installation completed using VirtualBox's installed implementation and Guest Additions. The actual guest reports build 26300.9457. BitLocker decryption completed, SFC reported no integrity violations, and DISM ScanHealth reported no component-store corruption. A powered-off protection snapshot was saved before WinPE testing; this is not the final qualified recovery baseline. The generated local guest account is `resurrectlab`; its password and auxiliary installation files are stored in the access-restricted ignored `var/provision/` directory. Logs are redacted. Do not rerun unattended preparation after an uncertain result; inspect the live VM and `installation.json` first. Normal telemetry to the Mac remains unqualified.

## WinPE servicing investigation

Host-side DISM mounting succeeds, but package inspection and installation fail with error 87 during PE-provider initialization. The same copied diagnostic WIM mounted inside actual WinPE successfully, and `/Get-Packages` succeeded. WinPE-WMI installation also succeeded there. This narrows the observed failure to the host servicing path; it does not establish its underlying cause. The remaining required components, full recovery-agent startup, trusted source servicing, and repeatable boot switching must still pass. Logs are retained on the guest under `C:\ResurrectQualification\` and screenshots under local `var/provision/`.

The native runtime JSON and the successful mount, package-query, and WMI-installation logs were subsequently retrieved to `var/provision/` through real Windows Guest Additions. A live optical-media change was followed by a nonresponsive WinPE guest; its VBox log was retained before a cold restart. That restart, with two optical devices attached, booted Windows instead of WinPE. Neither live media switching nor repeatable UEFI recovery selection is qualified by these trials. Component installation follows Microsoft's [optional-component procedure](https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/winpe-add-packages--optional-components-reference?view=windows-11); logs and successful runtime checks remain mandatory.
