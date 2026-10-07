# Architecture and durable lifecycle

```mermaid
flowchart TD
  UI[React dashboard] --> C[Mac FastAPI controller]
  E[PowerShell Windows endpoint] -->|HTTPS + HMAC heartbeats| C
  C -->|HTTPS + HMAC; mTLS supported| B[Windows bridge service]
  B -->|Fixed VBoxManage operations| V[Dedicated Windows 11 VM]
  R[WinPE Python recovery agent] -->|Signed polling and artifact upload| B
  R --> D[Offline Windows and EFI partitions]
  C --> DB[(SQLite incidents, approvals, events)]
  C --> M[Structured model diagnosis]
  M --> P[Deterministic policy and planner]
  P --> A[Exact-plan human approval]
  A --> B
```

The bridge is out of band relative to the Windows guest, not relative to the physical Windows host. A host outage is bridge unavailability and cannot be repaired by this deployment.

The model has no tools. It emits a typed diagnosis and named playbook. The policy rejects invented evidence IDs, unsupported tools, and playbooks lacking positive findings. The controller signs approved immutable plans with Ed25519. The bridge and WinPE have only its public key.

The approval to boot WinPE includes the required forced stop if Windows does not respond. The repair approval includes its controlled return to Windows after the action succeeds. Snapshot restoration has its own explicit repair plan and approval.

Both bridge and agent persist operation intent before side effects. Repeated operation IDs must have identical payloads; approvals cannot authorize a second operation. Startup marks in-progress operations uncertain rather than replaying them. CLI readers do not mark a live service's operations uncertain.

Controller row versions prevent lost updates when heartbeats, approval decisions, and orchestration race. Each transition and its event share a database transaction. There is one orchestrator process; multiple controller workers are unsupported.

Recovery logs are uploaded in hash-verified chunks before result delivery. The controller retrieves those artifacts before advancing to reboot. A missing or inconsistent artifact blocks progress. Tool output summaries are bounded; full command logs are retained separately. The recovery agent's RAM-backed state is not treated as persistent across VM reboots.

SQLite schema version 1 is initialized additively. Newer unknown schemas are rejected. Future schema changes need reviewed migrations, backup, and compatibility tests.

An incident is closed only after a new Windows boot, a fresh controller challenge, system and servicing checks, and six consecutive healthy heartbeats. Explicit operator reconciliation can restart verification after manual repair; it cannot directly mark the device healthy.

Playbook YAML files document the Python implementations. Executable policy and typed registries are authoritative; editing YAML cannot introduce a new command or lower approval requirements.
