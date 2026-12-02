import type { components } from "./api";
type Approval = components["schemas"]["ApprovalView"];
type Detail = components["schemas"]["IncidentDetail"];

// Server revalidates digest, evidence, session and endpoint liveness on every decision.
export function canDecide(
  role: string,
  approval: Approval,
  detail: Detail | null,
  now: number,
  fresh: boolean,
) {
  const current = detail?.approvals.find((a) => a.id === approval.id);
  const incident = detail?.incident;
  return Boolean(
    (role === "administrator" || role === "operator") &&
    fresh &&
    current &&
    !current.decision &&
    current.expires_at > now &&
    current.digest === approval.digest &&
    incident?.id === approval.incident_id &&
    incident.stage === "approval" &&
    incident.evidence &&
    incident.session_id === approval.plan.session_id &&
    incident.evidence_revision === approval.plan.evidence_revision &&
    JSON.stringify(incident.plan) === JSON.stringify(approval.plan) &&
    JSON.stringify(current.plan) === JSON.stringify(approval.plan),
  );
}
