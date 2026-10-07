# Implementation and release status

## Implemented software

- Controller persistence, monitoring, durable orchestration, strict model diagnosis, policy, approvals, incident memory, audit events, and verification.
- Windows bridge service wrapper, scoped signed APIs, actual VBoxManage discovery/state/boot/snapshot implementations, recovery job ledger, and artifact transport.
- PowerShell endpoint installer, signed telemetry, and challenge-triggered SFC/servicing/storage/service verification.
- WinPE Python agent, stable offline disk identification, registry/build inspection, BCD checks/repair, offline servicing/rollback, and complete command-log preservation.
- React dashboard with authentication, discovery, devices, heartbeats, incidents, approval review, verification progress, and replayable audit stream.
- Dependency locks, OpenAPI-derived frontend contract types, qualification, fault injection, backup, and acceptance export tooling.

## Validation recorded during implementation

The current test suite passes 34 tests on Python 3.12.10. Ruff, dependency checks, PowerShell syntax parsing, and the TypeScript/Vite production build pass. The login page was also visually inspected in a browser.

Local tests exercise policy rejection, scoped authentication, replay protection, approvals, operation deduplication, artifact integrity, state transitions, and verified closure. A real loopback TLS test requires client certificates and executes the installed VBoxManage for read-only discovery; existing VMs are excluded from its empty allowlist. PowerShell scripts have been syntax parsed and the TypeScript/Vite build is checked.

These checks do not qualify Windows guest repair.

## Gates still pending

| Gate | Status |
| --- | --- |
| Dedicated Windows 11 installation and powered-off baseline | Pending official ISO and guest setup |
| ADK/WinPE image and embedded Python runtime | ADK/WinPE not installed at inspection |
| Real Mac controller communication | Pending Mac address/configuration |
| Model API request | Pending model name and local credential |
| Windows service deployment under VBox-owning account | Not yet run |
| WinPE disk/agent/servicing and UEFI switching qualification | Not yet run |
| Real BCD recovery, three runs | Not yet run |
| Real system-file recovery, three runs | Not yet run |
| Actual failed-update recipe and recovery, three runs | Not yet qualified or run |
| mTLS across Mac, endpoint, recovery image, and browser | Local implementation checked; actual lab not yet run |

No real recovery acceptance run or production-ready release is claimed. The next work is provisioning and qualification using setup.md, followed by the three-case acceptance run.
