from sqlalchemy import select

from controller.db.models import Device, Incident


def previous_incidents(session, profile: dict, current_id: str) -> list[dict]:
    matches = []
    for incident in session.scalars(
        select(Incident)
        .where(Incident.closed_at.is_not(None), Incident.id != current_id)
        .order_by(Incident.opened_at.desc())
        .limit(100)
    ):
        device = session.get(Device, incident.device_id)
        if device and device.profile["windows_build"] == profile["windows_build"]:
            matches.append(
                {
                    "incident_id": incident.id,
                    "plan": incident.plan,
                    "evidence": incident.evidence,
                    "outcome": incident.outcome,
                    "duration_seconds": incident.closed_at - incident.opened_at,
                }
            )
        if len(matches) == 5:
            break
    return matches
