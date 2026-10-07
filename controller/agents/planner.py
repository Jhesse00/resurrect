from uuid import UUID

from controller.policies.engine import select_parameters
from shared.contracts import Diagnosis, Plan, Profile, Scan, Tool


def make_plan(
    diagnosis: Diagnosis, scan: Scan, profile: Profile, incident_id: str, revision: int
) -> Plan:
    parameters = select_parameters(diagnosis, scan, profile)
    return Plan(
        device_id=profile.device_id,
        incident_id=UUID(incident_id),
        session_id=scan.session_id,
        tool=Tool(diagnosis.playbook),
        parameters=parameters,
        evidence_revision=revision,
        explanation=diagnosis.explanation,
    )
