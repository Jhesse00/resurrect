# Operations and recovery of the controller

Run one controller worker. Use a process supervisor on macOS and the Windows service on the host. Restart with the same data directories; never clear the replay database or operation ledger to retry a repair.

For a consistent database backup, run `python -m scripts.backup SOURCE.sqlite NEW_BACKUP.sqlite`. Back up controller, bridge ledger, replay stores, verified artifacts, and protected configuration separately. SQLite's backup API handles WAL contents. Protect backups like live credentials and incident records.

To restore, stop the owning process, preserve the existing database and artifacts, verify the backup schema and identity, replace the intended database only, and restart in supervised reconciliation. A restored controller may refer to operations already performed by the bridge; inspect those operation IDs and actual VM state before any new action. Do not delete the bridge's approval-consumption records.

Inspect `Event` records for authentication, registration, approvals, state changes, diagnostics, results, and verification. The bridge's ledger also retains host operation and session events. Its service process writes exceptions and startup errors to the configured protected log path.

When an operation becomes uncertain, the system escalates rather than replaying it. The operator must compare the actual disk/VM state with the intended action. After real manual reconciliation, initiate fresh controller verification using the reconciliation endpoint; a heartbeat alone cannot close the incident.

The initial release has no automatic retention deletion, remote notification, independent audit notarization, or fleet service discovery. Disk capacity, TLS certificate expiry, SQLite backups, model-service availability, and service liveness are operator responsibilities.

Qualification or media changes require bridge restart and controller profile synchronization. Keep the dashboard build and generated API types from the same source revision as the backend.
