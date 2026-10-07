from shared.contracts import State


def heartbeat_state(
    last_seen: float | None,
    registered_at: float,
    now: float,
    interval: int,
    unreachable_after: int,
) -> State:
    age = now - (last_seen if last_seen is not None else registered_at)
    if age >= unreachable_after:
        return State.UNREACHABLE
    if age >= interval * 3:
        return State.DEGRADED
    return State.HEALTHY if last_seen is not None else State.UNKNOWN
