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

// Visual regression floor; browser checks cover geometry and keyboard behavior.
const css = fs.readFileSync(new URL("./src/style.css", import.meta.url), "utf8");
assert.ok(
  [...css.matchAll(/font-size:\s*([\d.]+)px/g)].every(([, size]) => Number(size) >= 12.5),
  "supporting text must stay at least 12.5px in every viewport",
);
const luminance = (hex) => {
  let value = hex.replace("#", "");
  if (value.length === 3) value = [...value].map((c) => c + c).join("");
  return value.match(/../g).map((c) => parseInt(c, 16) / 255)
    .map((c) => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
};
for (const theme of css.matchAll(/:root\s*\{([^}]+)\}/g)) {
  const tokens = Object.fromEntries([...theme[1].matchAll(/--([\w-]+):\s*(#[\da-f]+);/gi)].map(([, key, value]) => [key, value]));
  for (const surface of ["background", "card", "muted"]) {
    const values = [luminance(tokens["muted-foreground"]), luminance(tokens[surface])].sort((a, b) => b - a);
    assert.ok((values[0] + 0.05) / (values[1] + 0.05) >= 4.5, `muted text contrast on ${surface}`);
  }
}
assert.match(css, /button:disabled\s*\{[^}]*opacity:\s*1;/, "disabled text must not lose contrast through opacity");
console.log("PASS: supporting text size, theme contrast and readable disabled controls");
