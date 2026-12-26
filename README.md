# Resurrect — Agentic AI for Windows Boot Recovery

**An NYU capstone project by Johanne Hesse | Fall 2026**

Resurrect is an AI-assisted incident recovery prototype that helps IT technicians diagnose and recover Windows endpoints when the operating system cannot boot. It combines offline evidence collection, language-model-assisted diagnosis, deterministic policy checks and human authorization in a single recovery workflow.

## The problem

When a Windows device fails before login, conventional remote support agents may become unreachable. Technicians must collect evidence offline, decide whether a repair is supported, authorize the change and verify that the device is actually healthy after restarting.

Resurrect brings those steps into one traceable incident workflow.

## How it works

```mermaid
flowchart TD
    A[Missing Windows health reports] --> B[Incident opens]
    B --> C[Operator approves recovery boot]
    C --> D[WinPE collects offline evidence]
    D --> E[AI proposes a structured repair plan]
    E --> F{Policy and evidence checks}
    F -->|Unsupported or incomplete| G[Escalate to technician]
    F -->|Supported| H[Operator approves exact repair]
    H --> I[Execute approved recovery tools]
    I --> J[Reboot and verify Windows health]
    J --> K[Six consecutive healthy check-ins]
```

- **AI-assisted diagnosis:** A hosted DeepSeek model returns structured JSON with a proposed playbook and references to supporting evidence.
- **Orchestration:** A Python/FastAPI controller records incident state, findings, approvals and outcomes in SQLite.
- **Offline recovery:** A Windows host bridge controls a dedicated VirtualBox guest. WinPE gathers findings while the installed operating system is offline.
- **Safety and accountability:** Deterministic rules check each recommendation. Exact repair plans require separate operator authorization and signature verification before execution. The model cannot execute arbitrary commands.
- **Independent verification:** After repair, a PowerShell endpoint reports a fresh boot identity and health checks. An incident closes only after six consecutive healthy check-ins.
- **Operator dashboard:** A React interface displays evidence, repair proposals, approvals, escalation and verification status.

## Lab results

The capstone demonstration documented four observed cases on a dedicated Windows 11 VM.

| Scenario | Observed outcome |
| --- | --- |
| Startup configuration fault | Verified recovery; 6/6 healthy check-ins |
| System-file damage | Verified recovery; 6/6 healthy check-ins |
| Unsupported repair recommendation | Escalated before repair |
| Empty diagnosis after retry | Escalated before repair |

These results demonstrate two supported recovery paths and two correct stops under the tested conditions. They are individual lab observations, not a fleet-wide reliability estimate or production qualification.

## Technology

| Component | Stack |
| --- | --- |
| AI and orchestration | DeepSeek API, Python, FastAPI |
| Incident state | SQLite |
| Operator interface | React |
| Endpoint telemetry | PowerShell |
| Offline diagnostics and repair | Windows PE, BCDBoot, DISM, SFC |
| Lab hypervisor | VirtualBox |

## What I learned

Building Resurrect taught me how to integrate a language model into an operational workflow where its recommendations must be checked against evidence, constrained by fixed policy, and approved by a human. It also strengthened my experience with Windows troubleshooting, API development, virtualization, secure system design and incident documentation.

The project reinforced the importance of designing systems that can stop and escalate safely when a recommendation is incomplete or unsupported.

## Project status

Resurrect is a working **lab prototype** tested on one dedicated Windows 11 VM. Physical endpoint recovery, encrypted-disk access, larger-scale reliability and repeatable qualification require further work.

**Author:** Johanne Hesse — B.S. Information Systems and Technology, New York University

[Portfolio](https://johannehesse.dev) · [GitHub](https://github.com/Jhesse00)

---

## Developer documentation

The original implementation includes a real controller, Windows bridge, PowerShell endpoint, WinPE recovery agent, live React dashboard and lab tooling. Recovery actions call VirtualBox, BCDBoot, DISM and SFC implementations. There is no arbitrary command API or manual success control.

**Release status:** The documented capstone observations support the two demonstrated repair paths in the lab. Full repeatable guest acceptance and production qualification remain pending. The [implementation status](docs/status.md) records earlier engineering gates and test evidence; the capstone results above describe later observed runs.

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

A deliberately damaged Windows VM fails to boot; the Mac detects the outage; WinPE collects offline evidence after approved recovery boot; a specific repair receives approval and executes; Windows reboots; fresh endpoint telemetry and health checks pass; the incident closes automatically. Each of the three planned cases must pass three consecutive runs before release; failed-update recovery remains unqualified.
