# Dashboard validation

## Scope

Production frontend built locally. No backend, OpenAPI, dependencies or host/lab files changed. No deployment, real login, VM mutation or recovery acceptance run performed.

Live controller probe `curl -I https://100.100.24.40:8443` stopped at TLS with `CRYPT_E_NO_REVOCATION_CHECK (0x80092012)`. No certificate validation bypass, credentials or private keys used. Serve `dashboard/dist` from the existing Mac controller at its exact configured origin; local Vite has no API proxy and cannot perform real login.

**Demo ordering constraint:** `controller/agents/orchestrator.py` explicitly blocks recovery incidents for unqualified profiles. Register unqualified, observe telemetry, complete host qualification, restart bridge, then synchronize qualification **before** testing outage/recovery. Step 7 cannot remain after repair for an initially unqualified device. Frontend cannot change that safely; backend unchanged. Host qualification, actual fault injection and lab reset have no browser endpoints and remain host procedures.

## Files

- `src/main.tsx`: dense device/heartbeat/incident/approval/audit views; three-second polling with cursor replay; full incident lookup, logs, reconciliation; native accessible decision dialog, exact-plan guards, acknowledgement and explicit stale/error/loading states. Session cleanup and bounded requests prevent stale cross-session data.
- `src/style.css`: neutral operational surfaces, retained green/amber/red semantics, compact tables, fixed desktop navigation, responsive mobile navigation, focus rings; removed hero, metric grid, glow, gradients and display typography.
- `src/review.ts`: one typed decision guard shared with runnable checks; no generic component framework.
- `check.mjs`: dependency-free Node assert runner using existing TypeScript transpiler. Checks current exact-plan decision and rejection of viewer, expiry, stale data, missing detail, changed digest/revision/stage/session/plan and already-decided approval.
- `src/api.d.ts`: regenerated with `npm run types`; **no Git diff**.
- `dist/`: regenerated production artifact, ignored by Git.

## Endpoint audit by flow

| Flow | Browser wiring |
| --- | --- |
| 1. Login | `GET`, `POST`, `DELETE /api/session`; cookie remains same-origin. Explicit session check and expiry error. |
| 2. Discovery/register | `GET /api/discovery`, `POST /api/devices/{id}/register`. Shows qualification mode, bridge qualification, real discovered VM presence and pending controller qualification. Admin-only mutation; unqualified registration requires mode. Empty discovery explicit. |
| 3. Device/telemetry | `GET /api/devices`, `GET /api/devices/{id}/heartbeats`. Three-second refresh; boot, sequence, timestamps, health, agent and uptime. Accepted signed telemetry only; API does not expose raw signatures and UI says so. Null checks remain unknown. |
| 4. Incident/evidence/proposal | `GET /api/incidents`, `GET /api/incidents/{id}`, `GET /api/approvals`, `GET /api/events?after=...`, `GET /api/incidents/{id}/artifacts/{digest}`. Full persisted timeline independent of truncated audit buffer, arbitrary historical incident UUID lookup, collected log links, actual evidence and plan. Recovery boot and repair remain separate approvals. |
| 5. Human decision | `POST /api/approvals/{id}/decision` with generated `Decision` type and exact digest. Full evidence loaded before decision; checks role, freshness, expiry, session, revision, stage, digest and exact plan. Affirmative decision requires explicit review acknowledgement. Server remains final authorization boundary. |
| 6. Verification/closure | Polled incident detail, device and heartbeat endpoints show challenge, old boot, start, count, outcome, closure, persisted health-check events. No manual close/success action. `POST /api/incidents/{id}/reconcile` only for escalated incidents, with explicit manual-reconciliation confirmation; requests verification, not success. |
| 7. Qualification | `POST /api/devices/{id}/qualify` after fresh discovery reports qualified bridge profile; admin-only, registered pending profile, no active incident. Must precede recovery testing for initially unqualified device. |

All documented browser API routes wired. `/v1/heartbeats` intentionally never sent by browser: signed endpoint-agent ingestion, not operator action. Polling is the simpler alternative to existing `/api/ws`; no WebSocket machinery retained. Discovery has an untyped OpenAPI response, so its local shape follows controller and bridge implementation; remaining domain data uses generated schemas.

## Commands and actual results

```text
node check.mjs
PASS: exact-plan human decision; role, expiry, freshness, revision, stage, session and changed-plan guards

npm run types
openapi-typescript 7.13.0
../docs/openapi.json → src/api.d.ts

git diff --exit-code -- dashboard/src/api.d.ts
exit 0; no diff

npm run build
tsc -b && vite build
vite v6.4.4 building for production...
✓ 29 modules transformed.
dist/index.html                   0.46 kB │ gzip:  0.30 kB
dist/assets/index-p-E7SPmz.css    6.70 kB │ gzip:  2.16 kB
dist/assets/index-r2XsMmxw.js   246.22 kB │ gzip: 75.91 kB
✓ built in 1.21s

./.venv/Scripts/python.exe -m pytest -q
51 passed, 1 skipped, 1 warning in 9.46s
Warning: StarletteDeprecationWarning for installed httpx TestClient integration.

./.venv/Scripts/python.exe -m ruff check controller bridge shared endpoint tests
All checks passed!

git diff --check
exit 0; Windows LF/CRLF notices only
```

Repository-wide `ruff check .` also scans pre-existing untracked `.venv.broken-20261202/` and fails on four third-party pywin32 script findings. Scoped project-source lint passes. Initial lint command named nonexistent `recovery`; corrected command above passed. Neither issue changed files.

## Browser validation

Real Chromium at desktop 1440×1000 and mobile 390×844. Explicit browser-only fetch fixtures, visibly named as fixtures, tested rendering and request wiring; never included in application or represented as real recovery data. No uncaught app errors in tested interactions.

Verified discovery presence/pending state, heartbeat empty state, full incident fetch, artifact URL, exact decision POST payload, acknowledgement gating, escalation reconciliation POST, qualification synchronization POST, six-heartbeat closed display, empty-device state, and controller failure banner with decisions disabled. Native dialog initially focuses Cancel; keyboard Tab remains inside, Escape closes and restores focused trigger. Mobile page width stayed 390px; dialog buttons fit and scroll into view. Screenshots inspected for desktop table and mobile dialog; no overlaps found. Runnable checks cover read-only viewer authorization. Real authentication, artifact bytes, signed telemetry and actual repair remain unverified without lab access.

## No Slop UI review checklist

Source: upstream `SKILL.md`, `examples/review-checklist.md`, banned patterns and colour guidance, fetched from `LeoStehlik/no-slop-ui` master. Guidance read only; no upstream scripts or dependencies installed.

### Product Fit

- PASS — First screen is functional sign-in, followed by actual device table; no marketing hero.
- PASS — Workflow supports scan, inspect, compare evidence, decide, and verify.
- PASS — No invented metrics, charts, badges or activity; only API values and factual workflow rules.
- PASS — Real-data shape, empty states and long labels tested; unknown remains unknown.

### Layout

- PASS — Dense tables and section dividers, not oversized decorative cards.
- PASS — Fixed 240px desktop sidebar; normal responsive navigation, no floating shell.
- PASS — Framed UI limited to native modal; other sections use separators.
- PASS — No nested cards.
- PASS — Explicit 1000px/700px breakpoints, horizontal table scrolling, wrapping long IDs; desktop/mobile inspected without page overflow.

### Components

- PASS — Text actions, restrained 6px control radius; no decorative icon need or pill styling.
- PASS — Standard tables, labeled forms, navigation and native dialog patterns.
- PASS — Visible input labels, ordinary borders and explicit focus outlines.
- FAIL — Controls keep dimensions, but asynchronous evidence and error banners can change content height. Full layout-shift prevention is not claimed; content remains scrollable and actions stay gated.

### Visual Style

- PASS — No glass, gradients, gradient text, glow or background blobs.
- PASS — Controls 6px, native dialog 8px, status/alerts 4px; section cards removed.
- PASS — System typography, 24px page title, 18px sections, 14px body; no hero type.
- PASS — Neutral gray-green surfaces, green actions, amber warnings and red errors; not blue/purple monochrome.
- PASS — No shadows or floating-panel effects.

### Motion

- PASS — Hover changes background/text color only.
- PASS — No transform, bounce, spring, scale, slide or parallax.
- PASS — Loading placeholders and controls retain usable dimensions; existing data remains visible during polling. Initial data and error insertion can reflow as noted above, not animated movement.

### Copy

- PASS — Functional headings and labels.
- PASS — No eyebrow/headline pattern.
- PASS — No vague SaaS filler.
- PASS — Action-specific button text; mobile dialog actions wrap within viewport.

**Visual verdict: PASS under upstream rule (one Components miss; no section has more than one miss and no hard visual ban). Accessibility improvements verified for labels, focus, keyboard operation and responsive layout; not a formal WCAG audit. Live demo acceptance remains BLOCKED by TLS/lab access and qualification ordering, not falsely reported as passed.**
