# Implementation and release status

## Implemented software

- Controller persistence, monitoring, durable orchestration, strict model diagnosis, policy, approvals, incident memory, audit events, and verification.
- Windows bridge service wrapper, scoped signed APIs, actual VBoxManage discovery/state/boot/snapshot implementations, recovery job ledger, and artifact transport.
- PowerShell endpoint installer, signed telemetry, and challenge-triggered SFC/servicing/storage/service verification.
- WinPE Python agent, stable offline disk identification, registry/build inspection, BCD checks/repair, offline servicing/rollback, and complete command-log preservation.
- React dashboard with authentication, discovery, devices, heartbeats, incidents, approval review, verification progress, and replayable audit stream.
- Dependency locks, OpenAPI-derived frontend contract types, qualification, fault injection, backup, and acceptance export tooling.

## Validation recorded during implementation

The current test suite passes 49 tests on Python 3.12.10. Ruff passes after the acceptance-export changes. Dependency checks, PowerShell syntax parsing, and the TypeScript/Vite production build passed in prior implementation checks. The login page was also visually inspected in a browser.

Local tests exercise policy rejection, scoped authentication, replay protection, approvals, operation deduplication, artifact integrity, state transitions, and verified closure. A real loopback TLS test requires client certificates and executes the installed VBoxManage for read-only discovery; existing VMs are excluded from its empty allowlist. PowerShell scripts have been syntax parsed and the TypeScript/Vite build is checked.

These checks do not qualify Windows guest repair.

Acceptance exports now retain the actual incident-bound tool logs, verify their SHA256 hashes and size bounds, and fail acceptance when logs are missing, changed, or absent. Focused tests cover successful downloads, duplicate references, missing/corrupted/oversized logs, and invalid artifact paths. The latest read-only lab check still reports no installed ADK/WinPE, no generated Mac controller configuration, and the dedicated VM running; VM runtime state alone does not verify a healthy Windows installation.

The exporter observes the requested incident directly rather than searching the 100 most recent summaries. It uses monotonic observation deadlines, exports incomplete evidence as a failed run on timeout, and rejects a returned incident identity mismatch. After a persistent firmware stall was observed, the dedicated demo VM's log was preserved and a cold start restored Windows installation progress. The latest screen showed the next installation stage at 0%; installation completion remains unverified.

Official ADK and WinPE 10.1.26100.9457 installers have been downloaded locally and their Microsoft Authenticode signatures validated. The official Python 3.12.10 x64 embeddable archive was downloaded, checked against the vendor checksum, and its extracted executable's Python Software Foundation signature validated. Its actual isolated runtime passed native imports, typed contract roundtrip, Ed25519, SQLite transaction, and TLS context checks with the pinned recovery dependencies on this Windows host. Evidence is under ignored `var/prerequisites/`; see [lab preparation](lab-preparation.md). This scope is `WINDOWS_HOST_PACKAGING_ONLY`, not WinPE compatibility. The WinPE build now runs that probe before committing the image, and bootstrap qualification requires the probe to succeed again inside actual WinPE.

Timed-out commands retain partial logs; failed and uncertain repair logs are collected before escalation. Completed transfers are hash checked and reused, and multichunk downloads respect the authenticated rate limit.

The official Windows 11 x64 English ISO for build 26300.9457 was downloaded through Microsoft's official flow and verified against its published SHA256. Its genuine install.wim was copied locally with a recorded hash and observed Pro image index 6. A dedicated UEFI/TPM 2.0/Secure Boot/NAT VM was created using the real VBoxManage implementation; its unattended Windows 11 Pro installation was started. Installation completion, fresh Windows telemetry, and a healthy baseline have not yet been verified. The original four VMs remain outside the allowlist. A real guard test confirms duplicate provisioning is rejected without changing VM registration or the original receipt.

## Gates still pending

| Gate | Status |
| --- | --- |
| Dedicated Windows 11 installation and powered-off baseline | Verified ISO and dedicated VM created; installation started, completion/baseline pending |
| ADK/WinPE image and embedded Python runtime | Signed installers staged; installation and actual WinPE runtime pending |
| Real Mac controller communication | Pending Mac address/configuration |
| Model API request | Pending model name and local credential |
| Windows service deployment under VBox-owning account | Not yet run |
| WinPE disk/agent/servicing and UEFI switching qualification | Not yet run |
| Real BCD recovery, three runs | Not yet run |
| Real system-file recovery, three runs | Not yet run |
| Actual failed-update recipe and recovery, three runs | Not yet qualified or run |
| mTLS across Mac, endpoint, recovery image, and browser | Local implementation checked; actual lab not yet run |

No real recovery acceptance run or production-ready release is claimed. The next work is provisioning and qualification using setup.md, followed by the three-case acceptance run.

The attempted ADK offline layout ended with a native downloader payload-fetch failure. No complete ADK/WinPE layout was obtained. An additional WinPE download command was rejected by automatic approval review (`blocked by policy`; no further reason returned). Installation and WinPE acceptance are still pending; see lab-preparation.md for the observed scope.
