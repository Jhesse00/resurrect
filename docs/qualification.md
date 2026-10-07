# Real lab qualification

Qualification is an operator-controlled bootstrap process. It permits monitoring and read-only scans; it cannot approve disk repairs. It is separate from demo recovery acceptance.

## UEFI boot switching

VirtualBox UEFI uses firmware boot variables. Do not assume `--boot1 dvd` selects WinPE.

Boot the dedicated VM once with the recovery optical image selected in firmware, verify unattended agent startup, then inspect `VBoxManage modifynvram VM_UUID listvars`. Export the real `BootOrder` binary using `queryvar --name=BootOrder --filename=PATH`. Inspect the corresponding `Boot####` entries to identify Windows and optical recovery entries.

Create two local binary BootOrder files from those observed entry IDs: recovery-first and Windows-first. Each entry is a little-endian two-byte integer; preserve the remaining qualified entries. Record hashes. The bridge applies these exact files using `changevar`; prove both directions on this installed VirtualBox build. Missing or incorrect entries block qualification.

## Prepare and collect

Run `python -m scripts.prepare_profile` with the generated lab directory, dedicated-VM receipt, captured guest profile, WinPE ISO, repair WIM, actual baseline snapshot UUID, and both boot-order files. This creates an **unqualified** allowlist entry.

Restart the bridge after configuration changes. With controller `qualification_mode=true`, log in as admin and register the unqualified device through discovery/API. The dashboard identifies pending qualification. Capture genuine endpoint heartbeats.

Run these local host commands in order:

```powershell
.\.venv\Scripts\python.exe -m scripts.qualification start
# Wait for actual WinPE Python startup and offline scan completion.
.\.venv\Scripts\python.exe -m scripts.qualification collect
.\.venv\Scripts\python.exe -m scripts.qualification return-windows
```

The collector refuses success until the bridge has a real authenticated recovery session and a completed compatible scan. The scan checks stable identities, BitLocker, Windows build/edition, BCD, SFC verification, and package inventory. It also records the actual runtime probe inside WinPE; host packaging evidence cannot satisfy this gate. Inspect the runtime dependency versions and retained `runtime-startup.log` in addition to command logs.

Record real evidence artifacts for `mac_https`, `windows_heartbeat`, `service_account`, `trusted_servicing_source`, and `windows_return` using `qualification record --gate NAME --artifact PATH`. Review their contents; naming an arbitrary file does not prove a gate. Servicing-source evidence must include a successful controlled offline servicing trial against this Windows image.

`qualification seal` requires every gate, a closed recovery session, and a running VM. It records operator-reviewed evidence and enables the bridge profile. Restart the bridge, then POST `/api/devices/DEVICE_UUID/qualify` as the authenticated administrator to synchronize the controller profile. Disable controller qualification mode and restart it.

## Required failure qualification

For BCD and system-file scenarios, prove that the fixed lab injection causes a real boot failure and that the deterministic repair reverses it. Restore the powered-off baseline between qualification attempts.

For the update scenario, select an official package compatible with this exact image, establish its servicing/reversibility behavior, and qualify an actual interrupted or failed servicing recipe. Record package hash, affected builds, pending/CBS evidence, injected fault, and rollback/snapshot outcome. Add positively qualified post-update builds to the profile if required. Do not replace this gate with a generic boot fault labeled as an update failure.

There is intentionally no fabricated update-failure recipe in this checkout. The official OS image is staged, but a compatible update package and actual servicing-failure recipe have not been qualified. Offline rollback and snapshot execution are implemented, but the scenario remains unqualified until this experiment is performed.

After changes to media, Windows build, boot entries, disk identity, service account, or authentication, repeat the affected qualification gates. A `qualified` flag edited manually is not acceptance evidence.
