from uuid import uuid4

import pytest

from shared.contracts import Job, JobResult, Tool
from shared.ledger import Ledger


def test_duplicate_operation_never_reexecutes(tmp_path, profile):
    ledger = Ledger(tmp_path / "ledger.sqlite")
    job = Job(
        operation_id=uuid4(),
        device_id=profile.device_id,
        session_id=uuid4(),
        tool=Tool.SCAN,
    )
    ledger.submit(job)
    ledger.submit(job)
    assert ledger.claim(str(job.device_id), str(job.session_id)).operation_id == job.operation_id
    assert ledger.claim(str(job.device_id), str(job.session_id)) is None
    with pytest.raises(ValueError):
        ledger.submit(job.model_copy(update={"tool": Tool.BCD}))


def test_running_job_becomes_uncertain_on_restart(tmp_path, profile):
    path = tmp_path / "ledger.sqlite"
    ledger = Ledger(path)
    job = Job(
        operation_id=uuid4(),
        device_id=profile.device_id,
        session_id=uuid4(),
        tool=Tool.SCAN,
    )
    ledger.submit(job)
    ledger.claim(str(job.device_id), str(job.session_id))
    restarted = Ledger(path, recover_running=True)
    assert restarted.get(str(job.operation_id))["status"] == "uncertain"
    assert restarted.claim(str(job.device_id), str(job.session_id)) is None


def test_result_delivery_is_idempotent(tmp_path, profile):
    ledger = Ledger(tmp_path / "ledger.sqlite")
    job = Job(
        operation_id=uuid4(),
        device_id=profile.device_id,
        session_id=uuid4(),
        tool=Tool.SCAN,
    )
    ledger.submit(job)
    ledger.claim(str(job.device_id), str(job.session_id))
    result = JobResult(
        operation_id=job.operation_id,
        session_id=job.session_id,
        status="succeeded",
        output={"real": True},
    )
    ledger.complete(result)
    ledger.complete(result)
    assert ledger.get(str(job.operation_id))["status"] == "succeeded"
