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

## Current shadcn restyle review checklist

This section supersedes the historical visual verdict, asset names and browser pass above. Backend endpoint audit and qualification ordering remain unchanged.

- PASS — `src/main.tsx` and `src/style.css` now use light-default zinc/neutral tokens, OS-selected dark theme, 12px card surfaces, hairline borders, shallow shadows, muted sidebar pills, hand-written inline SVGs, grouped navigation, account block, sticky breadcrumb/search/live header, semantic badge pills and chevron sorts. Devices/Incidents have four equal real-data count tiles; no invented metrics.
- PASS — Devices, incidents, approval queue and events use separate sibling cards, never nested cards or hero panels. Queue has segmented Pending/Decided/Expired counts, device metadata and outlined Review affordance. Events use connected timeline markers, type pills, monospace IDs, relative/absolute times and collapsible payloads.
- PASS — Reserved error row is 28px (26px mobile), `visibility: hidden` when empty. Fixture sync error leaves queue tabs at y=280.96875 before/after. Single review-body scroller; background scroll locked while dialog/drawer open. Desktop review height/action top 880/862px; mobile 793.359375/698.671875px unchanged across delayed evidence. Cancel focus, j/k (indices 1/0), Enter review, Tab wrap, Escape and trigger focus return verified. Current evidence enables Deny; Approve remains disabled until acknowledgement. No fixture mutation sent.
- PASS — Both themes checked at 1440×1000 and 390×844, Devices/Approvals/review/Events. Sixteen final PNGs plus two reference PNGs in `C:/Users/johan/AppData/Local/hermes/cache/scratch/dash-fixture/`; `screenshots.json` lists all final PNGs. Browser-only injected `fixture.js` lives there, not repository or bundle. Synthetic API data: two devices, one incident, two pending approvals, six events. Every screen visibly labelled `BROWSER-ONLY FIXTURE · NO LIVE CONTROLLER`.
- PASS — Page scroll width never exceeds viewport; mobile normal page/client width 375px (15px browser scrollbar), modal width 390px. Review body client/scroll widths both 303px. Wide tables intentionally scroll inside card; mobile hint identifies this. Native drawer navigation and 72px desktop icon rail checked.
- PASS — Token text contrast against corresponding surfaces: light foreground 17.72, muted 5.68, success 6.81, warning 6.61, error 5.91; dark 18.07, 7.36, 11.21, 10.76, 8.63. Focus-visible ring retained. No animation; hover states instantaneous. Reduced-motion override retained.
- PASS — `node check.mjs`: both exact-plan safety and queue helper suites PASS. `npm run build`: success (30 modules). `npx tsc --noEmit`: exit 0. `git diff --check`: exit 0. `src/review.ts`, `src/queue.ts`, generated `src/api.d.ts`, package manifest and lockfile unchanged.
- Build assets: `dist/assets/index-BbWe_K4_.css` (18.89 kB), `dist/assets/index-LDEyneWk.js` (257.53 kB), `dist/index.html` (0.46 kB). Dist remains Git-ignored.

### Reference fidelity and deliberate omissions

Both requested `.md` URLs fetched; current public responses provide descriptions/install metadata, **not component source**. No API key requested or package installed. Live preview iframe DOM/classes and PNGs inspected instead.

- Dashboard Shell: adopted 244px sidebar, icon rail/drawer, brand/account blocks, grouped icon navigation, breadcrumb/search bar, equal count tiles, subtle bordered surfaces and sortable table rhythm. Used requested shadcn zinc instead of preview's cream/orange theme; no italic display heading.
- Approval Queue: adopted quiet divided request rows, two-level metadata, subtle badge/count pills, small outlined actions and j/k navigation. Segmented tabs follow requested target rather than preview's underline. Review remains sole entry to exact-plan authorization.
- Deliberately omitted chart/sparkline/trend/revenue decoration, theme switch, fonts/dependencies, bulk selection, swipe, undo, direct approve/reject shortcuts and rejection reason (API has none). No fake data in production.
- Remaining visual differences: recovery evidence/risk makes queue rows/dialog denser than generic expense preview; wide device table scrolls at 390px. Fixture label placement corrected in v2 below. Live mTLS authentication, artifact bytes, telemetry signatures and recovery acceptance **not verified**; no deployment, commit, push or host/VM changes.

## Visual polish v2 — current checklist

This checklist supersedes earlier visual measurements and build hashes.

- PASS — Removed empty review-error reservation and evidence/list/table/row minimum heights. Fixed dialog height and one main evidence scroller remain. Footer status reserves 44px desktop / 64px mobile, with a visible scroll-edge hairline/inset shadow and thin scrollbar. Incident/expiry text uses 13px body scale. Status, acknowledgement and action spacing tightened.
- PASS — All explicit supporting text sizes now 13px in both viewport rules. Existing muted tokens already satisfy 4.5:1; retained them rather than adding colors. Disabled controls use solid muted surface/text instead of opacity. Ratios computed from CSS variables (expanded `#fff`):

  | Muted text surface | Light `#666670` | Dark `#a1a1aa` |
  | --- | ---: | ---: |
  | Background (`#fafafa` / `#09090b`) | 5.44:1 | 7.76:1 |
  | Card (`#fff` / `#111113`) | 5.68:1 | 7.36:1 |
  | Muted / disabled (`#f4f4f5` / `#232326`) | 5.16:1 | 6.12:1 |

- PASS — Inspect is a small outline button with inherited hover/focus-visible states; Action header aligns with button text. Count tiles use reduced padding, 88px minimum equal height, semibold real counts. Description-to-count spacing reduced. No new navigation state or optional tile links added.
- PASS — Built dist served by `npx vite preview --host 127.0.0.1 --port 4174 --strictPort`. Scratch fixture injected with `Page.addScriptToEvaluateOnNewDocument` before navigation. Browser-only label is in normal flow; during native modal, scratch-only popover puts it in the 22px top gutter, above the 25.31px mobile dialog, never over content. No fixture code in production source.
- PASS — Delayed evidence (1.6–1.8s): desktop height/action top 880 / 875px before and after; mobile 793.359375 / 707.671875px before and after. Cancel stays focused. Blocked status fits reserved mobile slot (59px text within 64px). j/k focus indices 1/0, Enter review, forward/backward Tab wrap, Escape and trigger focus return verified through CDP key events. Full plan/digest reachable by review-body scroll.
- PASS — Poll failure changes `Live` to `Stale`; restored fixture changes it back to `Live`. No hard-coded live indicator independent of refresh result. Mobile page widths 375px normal / 390px modal at 390px viewport; no horizontal page or modal-body overflow. Device table scrolls internally (803px content / 341px client, scrollLeft 462px).
- PASS — All 16 v2 screenshots visually checked, light/dark at 1440×1000 and 390×844: `C:/Users/johan/AppData/Local/hermes/cache/scratch/dash-fixture/v2-{light,dark}-{1440,390}-{devices,approvals,review,events}.png`. `v2-captures.json` lists exact paths and overflow measurements; `v2-contrast.json` stores ratios. Fixture and evidence stay in scratch.
- PASS — `node check.mjs` prints both original PASS lines plus `PASS: supporting text size, theme contrast and readable disabled controls`. New regression floor first failed on small text, then passed after CSS fixes. `npm run build` succeeds (30 modules); `npx tsc --noEmit` exits 0. `git diff --check` exits 0 (line-ending notices only).
- Build assets: `dist/assets/index-pl3cz7UW.css` (19.43 kB, gzip 4.71 kB), `dist/assets/index-BV58vtGO.js` (257.53 kB, gzip 79.30 kB), `dist/index.html` (0.46 kB). Dist Git-ignored. `src/review.ts`, `src/queue.ts`, `src/api.d.ts`, `package.json`, lockfile unchanged. No deploy, commit or push. Live mTLS/lab acceptance remains outside this fixture-backed pass.
