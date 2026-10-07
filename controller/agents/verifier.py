from shared.contracts import Heartbeat


def qualifies(
    heartbeat: Heartbeat,
    challenge: str,
    issued_at: float,
    old_boot_id: str | None,
    received_at: float,
) -> bool:
    health = heartbeat.health
    return (
        heartbeat.boot_id != old_boot_id
        and str(health.check_id) == challenge
        and health.checked_at is not None
        and issued_at <= health.checked_at <= received_at + 60
        and health.passes()
    )
