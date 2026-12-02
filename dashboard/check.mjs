// Run: node check.mjs. No test-only runtime dependencies.
import assert from "node:assert/strict";
import fs from "node:fs";
import ts from "typescript";
const path = new URL("./src/review.ts", import.meta.url);
const source = fs.existsSync(path)
  ? fs.readFileSync(path, "utf8")
  : "export const canDecide = () => false;";
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022 },
});
const { canDecide } = await import(
  `data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`
);
const plan = {
  session_id: "session",
  evidence_revision: 2,
  tool: "repair_bcd",
};
const approval = {
  id: "approval",
  incident_id: "incident",
  digest: "digest",
  plan,
  decision: null,
  expires_at: 200,
};
const detail = {
  incident: {
    id: "incident",
    stage: "approval",
    session_id: "session",
    evidence_revision: 2,
    evidence: { findings: [] },
    plan,
  },
  approvals: [approval],
};
assert.equal(
  canDecide("operator", approval, detail, 100, true),
  true,
  "current exact plan must permit human decision",
);
for (const [role, request, evidence, now, fresh] of [
  ["viewer", approval, detail, 100, true],
  ["operator", approval, detail, 200, true],
  ["operator", approval, detail, 100, false],
  ["operator", approval, null, 100, true],
  ["operator", { ...approval, digest: "old" }, detail, 100, true],
  [
    "operator",
    approval,
    { ...detail, incident: { ...detail.incident, evidence_revision: 3 } },
    100,
    true,
  ],
  [
    "operator",
    approval,
    { ...detail, incident: { ...detail.incident, stage: "dispatch" } },
    100,
    true,
  ],
  [
    "operator",
    approval,
    { ...detail, incident: { ...detail.incident, session_id: "new" } },
    100,
    true,
  ],
  [
    "operator",
    approval,
    {
      ...detail,
      incident: {
        ...detail.incident,
        plan: { ...plan, tool: "restore_snapshot" },
      },
    },
    100,
    true,
  ],
  [
    "operator",
    approval,
    { ...detail, approvals: [{ ...approval, decision: "denied" }] },
    100,
    true,
  ],
])
  assert.equal(
    canDecide(role, request, evidence, now, fresh),
    false,
    "stale, unauthorized or changed review must block decisions",
  );
console.log(
  "PASS: exact-plan human decision; role, expiry, freshness, revision, stage, session and changed-plan guards",
);
const uiSource = fs.readFileSync(
  new URL("./src/queue.ts", import.meta.url),
  "utf8",
);
const uiModule = ts.transpileModule(uiSource, {
  compilerOptions: { module: ts.ModuleKind.ES2022 },
});
const { filterSort, approvalStatus } = await import(
  `data:text/javascript;base64,${Buffer.from(uiModule.outputText).toString("base64")}`
);
const rows = [
  { name: "Win 10", at: 10 },
  { name: "Win 2", at: 2 },
  { name: "Linux", at: null },
];
assert.deepEqual(
  filterSort(
    rows,
    " WIN ",
    (r) => r.name,
    (r) => r.at,
    "asc",
  ),
  [rows[1], rows[0]],
);
assert.deepEqual(
  filterSort(
    rows,
    "",
    (r) => r.name,
    (r) => r.at,
    "desc",
  ),
  [rows[0], rows[1], rows[2]],
);
assert.deepEqual(
  filterSort(
    rows,
    "absent",
    (r) => r.name,
    (r) => r.name,
    "asc",
  ),
  [],
);
assert.deepEqual(
  rows.map((r) => r.at),
  [10, 2, null],
  "sorting must not mutate polled state",
);
assert.equal(
  approvalStatus({ decision: null, expires_at: 200 }, 100),
  "pending",
);
assert.equal(
  approvalStatus({ decision: null, expires_at: 100 }, 100),
  "expired",
);
assert.equal(
  approvalStatus({ decision: "denied", expires_at: 100 }, 200),
  "decided",
);
console.log(
  "PASS: client filter/sort, null ordering, immutable state and pending/decided/expired queue counts",
);
