# Manual testing: Resurrect

Follow these stages in order. Commands labeled **host** run on the physical Windows PC, **guest** inside the dedicated Windows VM, and **Mac** on the controller machine. Replace uppercase placeholders with your actual values; never paste passwords or API keys into chat.

## 1. What you can test today

The software is implemented, but the real recovery demo is **not yet qualified**. Windows has reached the desktop in the dedicated VM, real guest command access works, the disk is fully decrypted, and its disk/EFI identities have been captured. SFC and DISM baseline health checks passed; a powered-off protection snapshot named `Windows-healthy-pre-WinPE` is saved. The final qualified baseline still needs boot switching and real telemetry. The ADK and WinPE add-on are installed, but WinPE image servicing currently fails with DISM error 87; image boot/runtime qualification remains pending.

Already available on the host:

- VM: `Resurrect-Demo-W11`, UUID `b85d0abe-ff97-4dfc-82f2-60445605444d`.
- Windows ISO: `var/media/Windows11_Client_x64_en-us_26300_9457.iso`.
- Repair source: `var/media/windows11-repair.wim`, Windows 11 Pro **index 6**.
- Signed ADK/WinPE installers and extracted Python runtime: `var/prerequisites/`.
- Provisioning password: protected local `var/provision/guest-password.txt`.

Do not run `create_demo_vm.ps1` again. Do not modify DC-FILE-01, CLIENT-HR-01, CLIENT-FIN-01, or FW-ALB-01. Their registration and storage must remain outside the recovery allowlist.

Open ordinary PowerShell on the **host**:

```powershell
Set-Location 'C:\Users\johan\Desktop\capstone agent\resurrect'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m scripts.preflight
```

Expected: the current suite passes 52 tests. Preflight reports the installed ADK/WinPE prerequisites, but its `NOT_RUN` integration fields remain intentional; passing tests or SDK presence cannot establish successful Windows repair.

Build the dashboard in the same host terminal:

```powershell
Push-Location dashboard
npm.cmd ci
npm.cmd run types
npm.cmd run build
Pop-Location
```

Expected: TypeScript/Vite completes without errors. The dashboard needs the configured controller to display live devices.

## 2. Confirm Windows really works before damaging it

Open VirtualBox Manager, select **Resurrect-Demo-W11**, and click **Show**. Inspect the current screen rather than relying on the saved installer screenshot. Let active installation finish. If firmware/setup is stuck, save the VM log and screen and investigate before taking a snapshot or injecting a fault. Do not overwrite the VM disk or restart unattended installation over it.

The baseline requires a working Windows desktop, not just a running VirtualBox process. Sign in with `resurrectlab` using the protected local password. Inside the **guest**, open Administrator PowerShell and run:

```powershell
Get-ComputerInfo | Select-Object WindowsProductName, WindowsVersion, OsBuildNumber
manage-bde -status
powercfg /hibernate off
sfc /scannow
DISM /Online /Cleanup-Image /ScanHealth
```

Expected: one Windows 11 Pro installation; BitLocker fully disabled; healthy integrity and servicing results. Resolve failures before continuing. Do not disable security features on the physical host to make this check pass.

Copy `scripts/capture_profile.ps1` into the guest and run it elevated:

```powershell
.\capture_profile.ps1 -OutputPath C:\resurrect-guest-profile.json
```

Preserve the resulting file on the host. It supplies actual Windows build and stable disk/partition identities. Do not invent those identities or assume the offline Windows volume will be `C:`.

## 3. Supply the addresses and model configuration

Find the **Mac** address: System Settings → Network → your active Wi-Fi/Ethernet connection → Details → TCP/IP → IPv4 address. Find the **host** address with:

```powershell
Get-NetIPAddress -AddressFamily IPv4
```

Use the physical LAN interface, not a virtual adapter. Both machines must communicate over the lab LAN. The host previously used `192.168.4.40/22`; recheck it. That subnet is `192.168.4.0/22` if the address and prefix are unchanged.

Choose your provider's HTTPS API base URL and an available model supporting JSON-schema Chat Completions. Configure its key locally on the Mac only. Follow [setup.md](setup.md) for credentials and certificate handling.

Generate configuration **once**, on the host:

```powershell
.\.venv\Scripts\python.exe -m scripts.configure_lab --mac-host MAC_IP --windows-host WINDOWS_IP --network LAB_CIDR --model-base-url PROVIDER_HTTPS_URL --model-name MODEL_NAME
```

Enter an administrator password at the local prompts. If `var/lab` already exists, inspect and use its configuration; do not delete it to regenerate enrolled secrets. In `var/lab/recovery.json`, set `repair_wim_index` to **6** for the staged Pro WIM. The generated default index is 1.

Copy the source/build and only the controller's required configuration/certificates to the Mac as described in setup.md. Preserve the `var/lab/` relative paths. Keep the CA private key, guest credential, and endpoint/recovery secrets off the Mac unless specifically needed by their role.

On the **Mac**, from the copied repository:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
pip install --no-deps -e .
export RESURRECT_CONTROLLER_CONFIG="$PWD/var/lab/controller.json"
read -s RESURRECT_MODEL_API_KEY
export RESURRECT_MODEL_API_KEY
python -m scripts.model_probe --base-url PROVIDER_HTTPS_URL --model MODEL_NAME
python -m scripts.serve controller --cert var/lab/pki/controller.pem --key var/lab/pki/controller.key
```

Expected: the model probe validates a real structured response, then the controller listens on HTTPS port 8443. Trust the lab CA in your browser before opening `https://MAC_IP:8443`. Sign in as `admin` using your generated password. Do not bypass certificate errors.

On the **host**, in a separate terminal:

```powershell
$env:RESURRECT_BRIDGE_CONFIG=(Resolve-Path var/lab/bridge.json).Path
.\.venv\Scripts\python.exe -m scripts.serve bridge --port 9443 --cert var/lab/pki/bridge.pem --key var/lab/pki/bridge.key
```

Allow the necessary firewall traffic with the lab network restrictions in setup.md. A bridge with an empty allowlist should discover no eligible devices; it must not offer the original VMs for recovery.

## 4. Install and qualify the real lab

This stage is mandatory before the destructive fault tests. Use [qualification.md](qualification.md) as the detailed runbook.

1. Run the staged ADK installer manually as Administrator and install **Deployment Tools**. Install the matching separate WinPE add-on. The attempted automatic download layout failed; the staged installers alone are not an installed SDK.
2. Build WinPE from an elevated ADK deployment-tools PowerShell. Use a **new** work directory:

   ```powershell
   .\scripts\build_winpe.ps1 -PythonRuntime '.\var\prerequisites\python-3.12.10-embed-amd64' -RecoveryConfig '.\var\lab\recovery.json' -CaCertificate '.\var\lab\pki\ca.pem' -RepairWim '.\var\media\windows11-repair.wim' -WorkDirectory '.\var\winpe-build-01' -OutputIso '.\var\media\resurrect-winpe.iso'
   ```

3. Install the normal endpoint inside the **guest**. Transfer `endpoint/installer.ps1`, its adjacent `heartbeat.ps1`, the generated `endpoint.json`, and `ca.pem` securely. From that directory, elevated:

   ```powershell
   .\installer.ps1 -ConfigPath .\endpoint.json -CaCertificate .\ca.pem
   Get-ScheduledTask -TaskName 'Resurrect Endpoint'
   ```

4. Shut Windows down normally. In VirtualBox, take a **powered-off** baseline snapshot of the dedicated VM after endpoint installation. Record its actual UUID. Boot Windows again and confirm it works.
5. Observe actual UEFI Windows/optical boot entries and capture the two boot-order files as instructed in qualification.md. Do not substitute guessed EFI entry numbers or `--boot1 dvd` for this qualification.
6. Prepare the unqualified profile with actual artifacts:

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.prepare_profile --guest-profile GUEST_PROFILE_PATH --recovery-iso .\var\media\resurrect-winpe.iso --repair-wim .\var\media\windows11-repair.wim --snapshot-id BASELINE_SNAPSHOT_UUID --recovery-boot-order RECOVERY_BOOT_ORDER_PATH --windows-boot-order WINDOWS_BOOT_ORDER_PATH
   ```

7. Restart the bridge to load the profile. In the dashboard choose **Discover allowlisted VMs**, then **Register for qualification**. Only the dedicated VM should appear. Confirm real heartbeats arrive about every 10 seconds.
8. Complete the `qualification start`, `collect`, and `return-windows` sequence from qualification.md. Require actual WinPE Python startup, authenticated polling, correct disk identities, runtime probe, scan evidence, and a real Windows return. An ISO build or host Python probe is insufficient.
9. Qualify the trusted servicing source against the actual installation. Install the bridge service under the account owning the VM registration, and verify service discovery. Stop the foreground bridge before starting its service. Record each required gate with real evidence, then seal qualification and synchronize the dashboard's qualified profile.
10. Enable and requalify mTLS as described in setup.md before release acceptance. Add client identities to the recovery image, endpoint, controller, and dashboard browser; preserve the new ISO hash.

Stop here if any gate fails. Missing WinPE runtime support, an incompatible repair source, wrong disk identity, or missing Mac connectivity cannot be replaced with mock data.

## 5. Test the real BCD recovery

**Prerequisites:** qualified lab, powered-off baseline snapshot, healthy Windows telemetry, working model service, and an operator transfer method for fault manifests/proofs.

The local fault tool is intentionally separate from the API and model. Prepare operator media or an authenticated lab file-transfer route before running it. The repository does not automatically transfer fault manifests into WinPE. Verify you can copy the manifest into WinPE and save its proof back to durable host storage; `X:` is lost on reboot. The WinPE image already includes `X:\Resurrect\fault_lab.py` and its dependencies.

On the **host**:

```powershell
.\.venv\Scripts\python.exe -m scripts.fault_lab prepare --case bcd --output .\var\fault-manifest.json
```

Expected: the tool validates the qualified VM and baseline snapshot and requests a real WinPE boot. Copy the generated manifest into WinPE using your prepared transfer route. In a **WinPE command prompt**:

```bat
cd /d X:\Resurrect
X:\Resurrect\python\python.exe fault_lab.py inject --manifest MANIFEST_PATH
```

Expected: only the identified offline EFI BCD is damaged; an adjacent `fault-proof.json` records the original and damaged hashes. Copy that proof to durable host storage **before** rebooting. Then on the **host**:

```powershell
.\.venv\Scripts\python.exe -m scripts.fault_lab return-windows
```

Confirm Windows actually fails to boot. Fault preparation itself interrupts telemetry; do not approve an incident while intentional setup is still in progress. Record the injection and return-to-Windows times in your evidence.

Watch the dashboard:

| Check | Expected real behavior |
| --- | --- |
| Detection | Degraded after three missed intervals; unreachable after 90 seconds with default thresholds |
| Hypervisor inspection | VM still exists; running state and missing guest telemetry recorded without claiming corruption from telemetry alone |
| First approval | Review and approve the exact `boot_recovery` plan |
| Recovery startup | WinPE agent connects; offline scan and actual BCD evidence appear |
| Second approval | Review evidence, device, parameters, and risk; approve the exact `repair_bcd` plan |
| Execution | Boot artifacts backed up; real BCDBoot logs/results recorded |
| Windows return | Recovery media detached and normal boot restored; new endpoint boot identity arrives |
| Verification | Six consecutive fresh healthy heartbeats plus challenged health checks pass |
| Closure | Incident automatically closes with `verified_recovery` |

Denial, expiry, invalid evidence, failed repair, or failed verification must prevent successful closure. A running VM, tool exit code, or one returned heartbeat is not a pass.

Export the actual incident from the **host**; substitute its dashboard UUID and your saved proof path:

```powershell
.\.venv\Scripts\python.exe -m scripts.acceptance --controller https://MAC_IP:8443 --ca .\var\lab\pki\ca.pem --incident-id INCIDENT_UUID --case bcd --fault-proof SAVED_FAULT_PROOF_PATH --output .\var\acceptance\bcd-01
```

If the controller requires mTLS, add `--client-cert` and `--client-key` for your authorized client identity. Enter the dashboard password locally. Expected: `Acceptance PASS`, `incident.json`, and hash-verified tool logs under `artifacts/`. Missing or corrupted logs prevent a pass. Inspect the export against the real qualification manifest; the exporter cannot prove observations you omitted or approve operations.

Restore the qualified baseline **only on the dedicated VM**, boot it, and confirm fresh healthy telemetry before each repeat. Use new evidence directories `bcd-02` and `bcd-03`. Keep all failed attempts as well as successful ones.

## 6. Other cases and negative checks

For system-file recovery, repeat stage 5 using `--case system_file`. The fixed local fault invalidates the beginning of `winload.efi`; the approved recovery must use real offline servicing with the qualified source. Export three separate runs using `--case system_file`. If diagnosis or servicing cannot support the repair, escalation is the correct outcome, not a demonstration pass.

The **failed-update case is not ready for manual acceptance**: an actual pinned servicing failure recipe has not been qualified. Do not manufacture an update flag or relabel a BCD fault. Its three real runs remain required for final completion.

After a qualified successful BCD run, check failure handling separately:

- Stop the bridge service: record bridge unavailability, not confirmed Windows corruption. Restore the service afterward.
- Shut the dedicated VM down normally: record a stopped VM distinctly from a running guest with missing telemetry.
- Stop its endpoint scheduled task: verify missed-heartbeat detection. This tests communication loss, not actual boot damage. Restart the task afterward.
- Deny an approval: verify that operation does not execute. Let another approval expire and verify it cannot execute.
- Reconnect the dashboard: persisted events should replay without losing the incident timeline.
- Restart the controller during a controlled run: verify durable state reconciliation; never resend an uncertain mutation with a new operation ID.

Use separate incidents/evidence for negative checks. They do not count as recovery acceptance runs.

## Record your results

For every run retain the case, baseline UUID, media/source hashes, fault proof, incident UUID, both approvals, actual tool logs, new boot identity, six-heartbeat verification, outcome, and elapsed recovery time. Keep evidence under ignored `var/acceptance/`; keep secrets out of screenshots and exports you share.

If a check fails, stop at that stage and save its exact error, incident UUID, VM state, and redacted logs. Do not click through approvals to force progress. Production/demo completion requires all three real cases to pass three consecutive times, plus the release hardening gates in [status.md](status.md).
