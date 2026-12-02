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
