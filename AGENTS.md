# Resurrect implementation rules

- Read `docs/status.md`, current contracts, and affected code before changing behavior.
- Preserve the dedicated VM allowlist. Do not modify an existing unrelated VM or physical Windows disk.
- Production paths must call real implementations. Fixtures and simulated responses belong only in tests.
- The model cannot generate commands, choose arbitrary paths, lower risk, authorize execution, or report recovery success.
- Add or modify a recovery tool only with typed inputs, deterministic implementation, evidence prerequisites, human approval for mutations, timeouts, result interpretation, and meaningful tests.
- Do not turn missing evidence into positive findings. Preserve unknown and uncertain states.
- A passing unit or local integration test is not a passing Windows recovery acceptance test. Record exact validation scope.
- Keep incident closure tied to fresh boot identity, challenge-bound health checks, and six consecutive healthy heartbeats. Never add a manual success control.
- Run Python tests/lint and frontend type/build checks for affected changes. Run real lab acceptance when media and machines are available; report unavailable prerequisites precisely.
- Secrets, PKI private keys, ISOs, WIMs, VM disks, and local incident data stay outside Git. Do not print credentials.
- Update `docs/status.md` when actual gates change. Do not describe unqualified update recipes, WinPE compatibility, or service deployment as tested.
