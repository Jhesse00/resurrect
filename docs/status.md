# Implementation and release status

## Implemented software

- Controller persistence, monitoring, durable orchestration, strict model diagnosis, policy, approvals, incident memory, audit events, and verification.
- Windows bridge service wrapper, scoped signed APIs, actual VBoxManage discovery/state/boot/snapshot implementations, recovery job ledger, and artifact transport.
- PowerShell endpoint installer, signed telemetry, and challenge-triggered SFC/servicing/storage/service verification.
- WinPE Python agent, stable offline disk identification, registry/build inspection, BCD checks/repair, offline servicing/rollback, and complete command-log preservation.
- React dashboard with authentication, discovery, devices, heartbeats, incidents, approval review, verification progress, and replayable audit stream.
- Dependency locks, OpenAPI-derived frontend contract types, qualification, fault injection, backup, and acceptance export tooling.

## Validation recorded during implementation

The current test suite passes 52 tests on Python 3.12.10. Ruff passes after the acceptance-export and provider-format changes. Dependency checks, PowerShell syntax parsing, and the TypeScript/Vite production build passed in prior implementation checks. The login page was also visually inspected in a browser.

Local tests exercise policy rejection, scoped authentication, replay protection, approvals, operation deduplication, artifact integrity, state transitions, and verified closure. A real loopback TLS test requires client certificates and executes the installed VBoxManage for read-only discovery; existing VMs are excluded from its empty allowlist. PowerShell scripts have been syntax parsed and the TypeScript/Vite build is checked.

These checks do not qualify Windows guest repair.

Acceptance exports now retain the actual incident-bound tool logs, verify their SHA256 hashes and size bounds, and fail acceptance when logs are missing, changed, or absent. Focused tests cover successful downloads, duplicate references, missing/corrupted/oversized logs, and invalid artifact paths.

The exporter observes the requested incident directly rather than searching the 100 most recent summaries. It uses monotonic observation deadlines, exports incomplete evidence as a failed run on timeout, and rejects a returned incident identity mismatch. After a persistent firmware stall was observed, the dedicated demo VM's log was preserved and a cold start restored Windows installation progress. Windows subsequently reached its desktop, Guest Additions 7.2.6 became available, and real guest command execution reported Windows build 26300.9457. Baseline capture refused the automatically encrypted disk; dedicated-guest BitLocker decryption was started and full baseline health verification is still pending.

The Mac address was supplied as 192.168.4.42. Local role secrets and PKI were generated for the real host/Mac addresses and protected with restricted ACLs. A real DeepSeek JSON-object handshake passed against https://api.deepseek.com using deepseek-flash and a locally read credential; the key was not printed or committed. Explicit JSON-object provider mode still validates responses against the strict Pydantic diagnosis contract. Tests verify both supported provider formats and rejection of extra response fields.

ADK Deployment Tools and the separate WinPE add-on are now installed; real preflight reports both present. Full image construction failed while adding WinPE-WMI: both the ADK and host DISM read-only package queries returned error 87, with PE-provider initialization errors. Logs are retained under ignored var/prerequisites/. No WinPE ISO or runtime qualification is claimed from this failed build. Builder fixes and further servicing diagnosis are in progress.

Official ADK and WinPE 10.1.26100.9457 installers have been downloaded locally and their Microsoft Authenticode signatures validated. The official Python 3.12.10 x64 embeddable archive was downloaded, checked against the vendor checksum, and its extracted executable's Python Software Foundation signature validated. Its actual isolated runtime passed native imports, typed contract roundtrip, Ed25519, SQLite transaction, and TLS context checks with the pinned recovery dependencies on this Windows host. Evidence is under ignored `var/prerequisites/`; see [lab preparation](lab-preparation.md). This scope is `WINDOWS_HOST_PACKAGING_ONLY`, not WinPE compatibility. The WinPE build now runs that probe before committing the image, and bootstrap qualification requires the probe to succeed again inside actual WinPE.

Timed-out commands retain partial logs; failed and uncertain repair logs are collected before escalation. Completed transfers are hash checked and reused, and multichunk downloads respect the authenticated rate limit.

The official Windows 11 x64 English ISO for build 26300.9457 was downloaded through Microsoft's official flow and verified against its published SHA256. Its genuine install.wim was copied locally with a recorded hash and observed Pro image index 6. A dedicated UEFI/TPM 2.0/Secure Boot/NAT VM was created using the real VBoxManage implementation; its unattended Windows 11 Pro installation was started. Installation completion, fresh Windows telemetry, and a healthy baseline have not yet been verified. The original four VMs remain outside the allowlist. A real guard test confirms duplicate provisioning is rejected without changing VM registration or the original receipt.

## Gates still pending

| Gate | Status |
| --- | --- |
| Dedicated Windows 11 installation and powered-off baseline | SFC and DISM baseline checks passed; protective powered-off snapshot saved; final boot-switching/telemetry qualification pending |
| ADK/WinPE image and embedded Python runtime | Actual runtime passed; required components installed and committed inside WinPE; full recovery ISO packaging pending |
| Real Mac controller communication | Address and local configuration supplied; Mac deployment/communication pending |
| Model API request | Real DeepSeek structured handshake passed; evidence-backed diagnosis acceptance pending |
| Windows service deployment under VBox-owning account | Not yet run |
| WinPE disk/agent/servicing and UEFI switching qualification | Not yet run |
| Real BCD recovery, three runs | Not yet run |
| Real system-file recovery, three runs | Not yet run |
| Actual failed-update recipe and recovery, three runs | Not yet qualified or run |
| mTLS across Mac, endpoint, recovery image, and browser | Local implementation checked; actual lab not yet run |

No real recovery acceptance run or production-ready release is claimed. The next work is provisioning and qualification using setup.md, followed by the three-case acceptance run.

The guest baseline checks subsequently completed: SFC reported no integrity violations and DISM ScanHealth reported no component-store corruption. The VM shut down normally and a real powered-off protection snapshot was saved as `4fc13585-20de-4af7-b1b2-ab9201479beb` (`Windows-healthy-pre-WinPE`). This snapshot is a lab protection point, not the final qualified recovery baseline. The short-path WinPE servicing test also returned error 87. Copies of the vendor WinPE hives parse with the offline Python reader, but native hive-load diagnostics fail on this host; the exact cause remains unproven.

The separate stock WinPE diagnostic image was built and booted in the dedicated VM. Its SHA256 is `3c5724444365777325d6c6a06fb881a4274265164dc3ff337ee1c92440cb6205`. The actual embedded Python probe passed with scope `WINPE_RUNTIME`: native imports, typed contracts, Ed25519, SQLite, and TLS context initialization. Screenshots are retained under ignored `var/provision/`. Diskpart reported the expected GPT disk GUID `cf9db46c-52a6-40bb-b976-66690f33e756`; the probe JSON was copied from RAM to `C:\ResurrectQualification\runtime-probe.json` on that observed disk. This credential-free diagnostic image has no recovery-agent startup, required optional components, or trusted repair source. It proves runtime compatibility only. Full image servicing, authenticated agent polling, and offline repair remain unqualified.

Actual persistent UEFI entries were subsequently exported: `Boot0001` describes the SATA-port-1 optical device, and `Boot0003` is Windows Boot Manager with the observed EFI partition GUID. The observed Windows order was `[3, 0, 1, 2]`. Applying `[1, 3, 0, 2]` through real `modifynvram changevar` selected WinPE and its runtime probe passed again. Local binary files and their hashes are retained under `var/provision/`. This proves one explicit recovery selection; the production image and both directions must still be qualified. DVD priority alone selected Windows once persistent firmware entries existed.

The earlier ADK offline layout ended with a native downloader payload-fetch failure, and an additional download command was rejected by automatic approval review (`blocked by policy`; no further reason returned). Subsequent user-authorized installation through the staged local installers succeeded. WinPE image servicing and acceptance are still pending; see lab-preparation.md for earlier evidence.

The required WMI, NetFX, Scripting, PowerShell, StorageWMI, DismCmdlets, and SecureStartup packages and their English language packs subsequently installed inside actual WinPE. All 14 installation logs report successful completion, package inventory reports Installed, and DISM committed the copied WIM. The retrieved image SHA256 is `dddc6962eeac305d36d97df1e339a9d1d42ceff4a9186e2027a7e9a31bd0ade9`. Explicit Windows BootOrder selection with recovery media detached returned the VM to its Windows desktop. Full recovery-agent startup and offline repair remain unqualified.

The builder now accepts a hash-pinned pre-serviced base and checks required component/language artifacts before packaging fresh application files. Its PowerShell syntax, early rejection guards, and package patterns against the real installed inventory passed. The complete build subsequently ran on 2026-12-02. The first attempt stopped at the reparse-point guard because the pinned base already contains a DISM-mounted `\Resurrect` tree whose files carry the WIM reparse tag `0x80000008`; the guard now rejects only name-surrogate (link) tags. The second attempt produced `resurrect-recovery-04.iso` (8740806656 bytes, SHA256 `4fb670686647f7cf4d05777d3a12e1ac67ad1a4e9847d11cf3ec10c6afa27e9f`). It has not been booted. The Mac controller is reachable over Tailscale and serves the dashboard behind mTLS; the bridge is not installed. These packaging changes are pending actual full-image qualification; they do not enable or claim successful recovery.
