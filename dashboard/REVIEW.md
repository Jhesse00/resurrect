# Dashboard validation

## Scope

Production frontend built locally. No backend, OpenAPI, dependencies or host/lab files changed. No deployment, real login, VM mutation or recovery acceptance run performed.

Live controller probe `curl -I https://100.100.24.40:8443` stopped at TLS with `CRYPT_E_NO_REVOCATION_CHECK (0x80092012)`. No certificate validation bypass, credentials or private keys used. Serve `dashboard/dist` from the existing Mac controller at its exact configured origin; local Vite has no API proxy and cannot perform real login.

**Demo ordering constraint:** `controller/agents/orchestrator.py` explicitly blocks recovery incidents for unqualified profiles. Register unqualified, observe telemetry, complete host qualification, restart bridge, then synchronize qualification **before** testing outage/recovery. Step 7 cannot remain after repair for an initially unqualified device. Frontend cannot change that safely; backend unchanged. Host qualification, actual fault injection and lab reset have no browser endpoints and remain host procedures.

## Files and adopted patterns

- `src/main.tsx`: collapsible 240px/80px sidebar; native mobile drawer; Devices, Incidents, Approvals, Events, Qualification navigation; labelled header filter; sortable device/incident tables; compact approval queue with pending/decided/expired counts; j/k row focus and Enter review. All mutations still use existing handlers and exact-plan dialog. Cancel gets initial focus; explicit Tab wrap, Escape and trigger-focus return preserved.
- `src/style.css`: existing neutral green/amber/red palette, solid surfaces, dense rows, understated underline tabs, 900px drawer breakpoint, 44px mobile buttons. Reserved status slots, fixed scrollable tables/queue/heartbeat/incident regions and fixed modal body keep async loading/errors from moving surrounding controls. Review evidence has one body scroller, full parameters and risk remain reachable; no evidence truncation.
- `src/queue.ts`: client-only immutable filter/sort and pending/decided/expired classification; null sort values stay last.
- `check.mjs`: retains every safety assertion; adds real helper checks for filtering, sorting, null ordering, immutability and queue expiry boundaries.
- `REVIEW.md`: endpoint audit retained; current checks and item-by-item review below.
- `src/review.ts`, `src/api.d.ts`, `package.json`, lockfile: unchanged. Production `dist/` regenerated, Git-ignored.

Patterns studied from public live-preview pages; no API key, account, component install, copied component source or dependency added:

- [Dashboard Shell — Isaiah / bjork-ui (MIT)](https://21st.dev/@isaiahbjork/components/app-dashboard-shell): adopted collapsible solid sidebar, narrow-screen drawer, search-header pattern, sortable/filterable table. Header search deliberately filters already-fetched records, not remote/global search. Qualification reuses guarded discovery flow.
- [Approval Queue — Mark Yo / karaui (MIT)](https://21st.dev/@my/components/approval-queue): adopted status counts, row list, j/k navigation and Enter to open exact-plan review. Added explicit Expired tab so expired undecided requests do not disappear or count as decisions. Counts describe loaded API records, not invented totals.
- Dropped KPI cards, sparklines, charts, revenue, bulk selection/approval, swipe actions, undo toast, single-key approve/reject, theme toggle, motion library and transform animations. They add non-product decoration or bypass irreversible, per-incident human authorization.
- Rejection reason omitted: generated `Decision` schema accepts only `approve` and `digest`. No backend/API change.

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
cd dashboard && node check.mjs
PASS: exact-plan human decision; role, expiry, freshness, revision, stage, session and changed-plan guards
PASS: client filter/sort, null ordering, immutable state and pending/decided/expired queue counts

cd dashboard && npm run build
> resurrect-dashboard@0.1.0 build
> tsc -b && vite build
vite v6.4.4 building for production...
✓ 30 modules transformed.
dist/index.html                   0.46 kB │ gzip:  0.30 kB
dist/assets/index-Cn8Y1Ppe.css   11.10 kB │ gzip:  3.11 kB
dist/assets/index-CdofIKQw.js   252.33 kB │ gzip: 77.83 kB
✓ built in 1.14s

./.venv/Scripts/python.exe -m pytest -q
51 passed, 1 skipped, 1 warning in 6.68s
Warning: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.

git diff --check
exit 0; LF/CRLF notices only
```

`git diff --stat` lists only `dashboard/REVIEW.md`, `dashboard/check.mjs`, `dashboard/src/main.tsx`, `dashboard/src/style.css`. New untracked `dashboard/src/queue.ts` is also within scope. `git diff --exit-code -- dashboard/src/review.ts dashboard/src/api.d.ts dashboard/package.json dashboard/package-lock.json` exits 0.

All required commands run against working tree. No API generation needed: generated types unchanged. Existing untracked `.venv.broken-20261202/` predates this task and was not read or modified. Diff scope check below records dashboard-only changes; new `src/queue.ts` also dashboard-only.

## Browser validation — current pass

Real Chromium at desktop 1440×1000 and mobile 390×844. Labelled browser-only `fetch` fixtures injected through CDP before app boot, stored in browser tool scratch workspace only. Fixture code is absent from repository and production bundle. No live controller requests, credentials, keys, certificate bypass, VM operations or real recovery acceptance performed.

Verified:

- Device sort toggles `aria-sort` to descending and reverses names; header filter returns correct row or explicit empty state. No mutation of polled state.
- Queue counts Pending 1 / Decided 1 / Expired 1 from fixture response. Two pending rows: j focuses index 1, k returns index 0. Enter opens guarded dialog; neither key submits decision. Decided/expired review remains blocked by unchanged guard.
- Delayed evidence: desktop dialog height 880px before/after; action top 878px before/after. Deny/approve initially disabled; loaded current evidence enables deny, approval stays disabled until acknowledgement. Fixed incident evidence panel remains 620px before/after loading.
- Exact decision fixture POST: `/api/approvals/33333333-3333-4333-8333-333333333333/decision`, body `{"approve":true,"digest":"dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"}`. No extra fields or bulk action.
- Fixture controller error: queue tabs top 264px before/after error insertion; stale status visible, decisions disabled. Native modal status/actions remain fixed.
- Desktop collapse: 80px sidebar, accessible full navigation labels retained. Mobile drawer opens and navigation closes it. Page scroll width 390px at 390px viewport; desktop 1440px at 1440px viewport. Tables scroll inside their bounded regions with mobile scroll hint.
- Mobile dialog bounds x=17..373, y=25.31..818.67; action region y=705.67..801.67, all buttons fit. Cancel initially focused. Tab from last action wraps into dialog review body; Escape closes and restores `.queue-item` focus. Body scroll reaches complete exact plan; risk wording remains present and artifact links wrap without body horizontal overflow.
- Desktop queue, mobile device table and mobile review screenshots inspected. No overlap or clipped action buttons. Reserved status space is functional, not decorative; full formal WCAG audit not claimed.

Current screenshots live only in browser scratch workspace: `desktop-queue-final.png`, `mobile-devices-final.png`, `mobile-review-final.png`. Live authentication, artifact bytes, signed telemetry and actual recovery remain unverified without mTLS/lab access. Previous pass's broader endpoint fixture validation remains historical, not presented as rerun here.

## No Slop UI review checklist

Source: upstream `SKILL.md`, `examples/review-checklist.md`, banned patterns and colour guidance, fetched from `LeoStehlik/no-slop-ui` master. Guidance read only; no upstream scripts or dependencies installed.

### Product Fit

- PASS — First screen is functional sign-in, followed by actual device table; no marketing hero.
- PASS — Workflow supports scan, inspect, compare evidence, decide, and verify.
- PASS — No invented metrics, charts, badges or activity; only API values and factual workflow rules.
- PASS — Real-data shape, empty states and long labels tested; unknown remains unknown.

### Layout

- PASS — Dense tables and section dividers, not oversized decorative cards.
- PASS — Fixed 240px sidebar, 80px collapsed rail and native mobile drawer; no floating decorative shell.
- PASS — Framed UI limited to native modal; other sections use separators.
- PASS — No nested cards.
- PASS — Explicit 1100px/900px constraints, bounded table scrolling and wrapping long IDs; 1440px/390px widths verified without page overflow.

### Components

- PASS — Text actions, restrained 6px control radius; no decorative icon need or pill styling.
- PASS — Standard tables, labeled forms, navigation and native dialog patterns.
- PASS — Visible input labels, ordinary borders and explicit focus outlines.
- PASS — Fixed status/error slots; bounded tables, queue, heartbeat and incident evidence regions; fixed-height modal with scrollable body and reserved decision status. Delayed evidence and error-insertion geometry measured unchanged. Full evidence remains scrollable; no safety content hidden.

### Visual Style

- PASS — No glass, gradients, gradient text, glow or background blobs.
- PASS — Controls 6px, native dialog 8px, status/alerts 4px; section cards removed.
- PASS — System typography, 24px page title, 18px sections, 14px body; no hero type.
- PASS — Neutral gray-green surfaces, green actions, amber warnings and red errors; not blue/purple monochrome.
- PASS — No shadows or floating-panel effects.

### Motion

- PASS — Hover changes background/text color only.
- PASS — No transform, bounce, spring, scale, slide or parallax.
- PASS — Loading/error states preserve region dimensions; previous data remains visible during polling. Explicit navigation/discovery expands by user action, not an asynchronous surprise.

### Copy

- PASS — Functional headings and labels.
- PASS — No eyebrow/headline pattern.
- PASS — No vague SaaS filler.
- PASS — Action-specific button text; mobile dialog actions wrap within viewport.

**Visual verdict: PASS. All checklist items pass; no remaining checklist misses. Hard visual bans absent. Live demo acceptance still BLOCKED by mTLS/lab access and qualification ordering. This is fixture-backed frontend validation, not a claim of live recovery acceptance.**
