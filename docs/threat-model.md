# Threat model and operational boundaries

Trust the enrolled hypervisor host, controller administrator, qualified recovery media, Windows endpoint, and vetted deterministic tool implementations. The model, captured logs, historical incident text, and network are not trusted to authorize actions.

| Threat | Implemented control |
| --- | --- |
| Arbitrary model-generated commands | No command schema, shell API, or model tools; enum-only plans |
| Unsupported or invented diagnosis | Referenced evidence validation and tool-specific prerequisites |
| Forged recovery approval | Controller-only Ed25519 signing secret; public verification on host and WinPE |
| Replay or tampered request | HMAC over exact request target/body, timestamp window, durable nonce uniqueness |
| Approval reused or plan changed | Immutable digest, incident/session/revision binding, durable consumption |
| Duplicate mutation after timeout | Persistent operation ID and uncertain-state reconciliation |
| Wrong disk or VM | Dedicated UUID allowlist, medium ancestry, guest GPT/partition identity checks |
| Untrusted servicing source | Qualified source version/edition/language and pinned SHA256 |
| Browser misuse | Secure HttpOnly SameSite cookie, origin enforcement, role checks, authenticated WebSocket |
| Network impersonation | Verified HTTPS; required client certificates supported by serving and clients |
| Premature success | Challenge-bound post-reboot checks and transactional closure |

The local configuration and lab CLI are administrator-controlled. Possession of host administrator rights can alter qualification evidence, snapshots, secrets, and SQLite history; this is not an independently tamper-proof forensic appliance. Protect local credentials, recovery media, and backups. Audit records are durable application records, not externally notarized logs.

Read-only scan collectors may write diagnostic logs to WinPE RAM and assign temporary drive letters. Windows servicing, boot modification, registry mutation, disk repair, and snapshot restore cannot execute through the read-only job.

The baseline excludes encrypted and multi-installation disks. Ambiguous target identity, incompatible media, unsupported states, timeouts, lost recovery connectivity, and failed verification escalate. A service account seeing no registered VM is a deployment fault, not proof of guest OS corruption.

Credentials can be rotated by adding a new scoped key ID locally, installing it on the intended component, verifying it, and then removing the prior ID. Do not rotate an active incident's recovery identity without reconciliation. Keep CA private keys offline and rotate expiring certificates before the lab run.

Persisted tool artifacts may contain Windows paths, identifiers, and servicing details. Restrict access and set a local retention policy. There is no outbound email, chat message, or third-party notification feature.
