from controller.agents.health import heartbeat_state
from shared.contracts import State


def test_detection_thresholds_and_unseen_device():
    assert heartbeat_state(None, 100, 110, 10, 90) == State.UNKNOWN
    assert heartbeat_state(100, 100, 129, 10, 90) == State.HEALTHY
    assert heartbeat_state(100, 100, 130, 10, 90) == State.DEGRADED
    assert heartbeat_state(100, 100, 190, 10, 90) == State.UNREACHABLE
