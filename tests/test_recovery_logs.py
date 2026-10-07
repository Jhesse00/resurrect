"""Exercise a real timed-out child; no offline disk or VM mutation."""

import subprocess
import sys

import pytest

from recovery_agent.tools import RecoveryTools


def test_command_timeout_preserves_partial_logs_and_raises_uncertainty(profile, tmp_path):
    tools = RecoveryTools(profile, {"log_dir": str(tmp_path)})
    with pytest.raises(subprocess.TimeoutExpired):
        tools.run(
            "timeout-probe",
            [
                sys.executable,
                "-c",
                "import time; print('partial evidence', flush=True); time.sleep(5)",
            ],
            timeout=0.5,
        )
    artifacts = list(tmp_path.glob("timeout-probe-*.log"))
    assert len(artifacts) == 1
    content = artifacts[0].read_text(encoding="utf-8")
    assert "partial evidence" in content
    assert "outcome uncertain" in content
