# Resurrect

Evidence-driven recovery of a dedicated Windows 11 VirtualBox VM from a Mac controller.

The repository contains a real controller, Windows bridge, PowerShell endpoint, WinPE recovery agent, live React dashboard, and lab tooling. Recovery actions call VirtualBox, BCDBoot, DISM, and SFC implementations. There is no arbitrary command API or manual success control.

**Release status: not yet qualified for the real demo.** Local software tests and local TLS/hypervisor checks are separate from guest recovery acceptance. See [implementation status](docs/status.md) for the remaining gates.

## Start here

For a guided manual test on the current lab, start with [manual testing](docs/manual-testing.md). It separates checks available now from recovery tests requiring qualification.

1. Read [setup](docs/setup.md) to obtain media, configure addresses, generate secrets, and start the components.
2. Follow [lab qualification](docs/qualification.md) before allowing disk-changing operations.
3. Run the [demo and acceptance procedure](docs/demo.md).
4. Review [architecture](docs/architecture.md) and [threat model](docs/threat-model.md).

## Local development checks

From this directory on Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check controller bridge shared recovery_agent scripts tests
.\.venv\Scripts\python.exe -m scripts.export_api
cd dashboard
npm.cmd ci
npm.cmd run types
npm.cmd run build
```

The `integration` pytest marker runs real loopback mTLS/HMAC and read-only VirtualBox discovery when VirtualBox is available. These tests do not damage or boot any VM and do not count as recovery acceptance.

Test fixtures are confined to `tests/`. Production modules contain real implementations and reject unqualified or unsupported operations.

## Completion gate

A deliberately damaged Windows VM fails to boot; the Mac detects the outage; WinPE collects offline evidence after approved recovery boot; a specific repair receives approval and executes; Windows reboots; fresh endpoint telemetry and health checks pass; the incident closes automatically. Each of the three supported cases must pass three consecutive runs before release.
