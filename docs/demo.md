# Demo and acceptance procedure

## Before the audience run

Complete qualification, prove Mac-to-host HTTPS, and confirm actual Windows heartbeats in the dashboard. Verify snapshots are powered off and restorable, disk identities match, media hashes are unchanged, and the model service returns schema-valid output.

Keep the original four VMs outside the allowlist. Use `Resurrect-Demo-W11` only. Have the qualified baseline available for manual lab reset; reset is not counted as an automatic repair unless it was the approved incident plan.

## BCD and system-file cases

1. Begin with a healthy VM and genuine endpoint telemetry.
2. Run `python -m scripts.fault_lab prepare --case bcd` (or `system_file`) on the host. It validates the dedicated VM and powered-off baseline snapshot, produces a manifest, and boots WinPE for the intentional fault.
3. Copy the fault manifest and `scripts/fault_lab.py` plus its required modules into WinPE using the lab's prepared media. Run the local `inject` command with that manifest. It operates only in WinPE and on the identified offline disk; BCD is replaced with invalid contents or the first 4096 bytes of `winload.efi` are invalidated. Save the resulting fault proof outside WinPE before reboot.
4. Run `fault_lab return-windows` on the host. The damaged Windows installation must actually fail to boot. Fault preparation may itself cause missed heartbeats; record timing, let the orchestrator inspect the resulting failure, and do not approve a plan until intentional fault setup is complete.
5. Observe missed-heartbeat detection, real hypervisor evidence, and the first approval request in the Mac dashboard.
6. Approve entry into WinPE. Observe authenticated agent startup and collected offline findings.
7. Review the proposed repair, actual evidence, and risk. Approve its exact plan.
8. Observe deterministic repair results, preserved logs, normal boot, fresh endpoint telemetry, verification progress, and automatic incident closure.
9. Export the actual incident using `scripts.acceptance` with its incident UUID, fault proof, case, CA, controller URL, and a new evidence directory. Human approvals occur in the dashboard; the exporter cannot approve or repair.

Repeat each case three times, restoring the qualified baseline and performing fresh boot/health verification between runs. A failed verification or uncertain operation is an escalation, not a completed demo.

## Failed-update case

Use only the qualified actual servicing failure recipe from the lab manifest. Show pending/package/CBS evidence and either supported offline rollback or explicit approval of the known-good snapshot. The failed-update scenario cannot be demonstrated from a fabricated status field or a BCD fault renamed as an update issue.

## Uncertain or escalated recovery

Stop automatic mutation. Inspect bridge ledger, actual VM state, and saved artifacts. Reconcile manually under the lab runbook; do not resend uncertain operations with a new operation ID. After actual Windows repair/reboot and closing the WinPE session, an authorized operator can POST `/api/incidents/INCIDENT_UUID/reconcile`. This starts fresh verification and cannot declare success.

## Evidence bundle

Retain the qualified profile/media versions, fault proof, state-transition timeline, collected findings and tool artifacts, both human approvals, action results, post-reboot challenge responses, and incident outcome/duration. Review the acceptance export against the actual lab manifest before signing off the release.

The acceptance exporter downloads referenced tool logs into `artifacts/` using their SHA256 digests as filenames. It checks their hashes and size bounds and records download failures in `exported_artifacts`. Missing, changed, or absent logs prevent an acceptance pass; metadata alone is insufficient.

The exporter reads the specified incident directly, including incidents older than the recent dashboard summary list. If observation times out, it retains the available evidence with `observation_timed_out: true` and reports failure rather than assuming eventual recovery.
