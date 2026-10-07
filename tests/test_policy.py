import time
from uuid import uuid4

import pytest
from pydantic import ValidationError

from controller.policies.engine import select_parameters
from shared.contracts import Diagnosis, Finding, Scan


def evidence(profile, category="bcd", **observed):
    finding = Finding(
        id=uuid4(),
        category=category,
        observed=observed,
        collector="test",
        collected_at=time.time(),
    )
    return Scan(
        device_id=profile.device_id,
        session_id=uuid4(),
        findings=[finding],
        compatible=True,
    )


def diagnosis(scan, playbook="repair_bcd", category="boot_configuration_corruption"):
    return Diagnosis(
        diagnosis=category,
        confidence=0.9,
        evidence_ids=[scan.findings[0].id],
        playbook=playbook,
        explanation="Observed evidence",
    )


def test_valid_bcd(profile):
    scan = evidence(profile, invalid=True)
    assert select_parameters(diagnosis(scan), scan, profile).snapshot_id is None


@pytest.mark.parametrize("bad", ["arbitrary_shell", "powershell", "format_disk"])
def test_unknown_tools_rejected(bad):
    with pytest.raises(ValidationError):
        Diagnosis(
            diagnosis="unknown",
            confidence=0.9,
            evidence_ids=[uuid4()],
            playbook=bad,
            explanation="bad",
        )


def test_high_confidence_does_not_replace_evidence(profile):
    scan = evidence(profile, invalid=False)
    with pytest.raises(ValueError):
        select_parameters(diagnosis(scan), scan, profile)


def test_hallucinated_reference_rejected(profile):
    scan = evidence(profile, invalid=True)
    value = diagnosis(scan)
    value.evidence_ids = [uuid4()]
    with pytest.raises(ValueError):
        select_parameters(value, scan, profile)


def test_pending_is_not_failure_evidence(profile):
    scan = evidence(profile, "updates", pending=True, failure_evidence=False)
    with pytest.raises(ValueError):
        select_parameters(diagnosis(scan, "rollback_update", "update_failure"), scan, profile)


def test_update_selects_supported_pending_reversal(profile):
    scan = evidence(profile, "updates", pending=True, failure_evidence=True)
    assert (
        select_parameters(
            diagnosis(scan, "rollback_update", "update_failure"), scan, profile
        ).update_mode
        == "revert_pending"
    )


def test_snapshot_requires_update_evidence_and_qualified_identity(profile):
    scan = evidence(profile, "updates", failure_evidence=True)
    assert (
        select_parameters(
            diagnosis(scan, "restore_snapshot", "update_failure"), scan, profile
        ).snapshot_id
        == profile.baseline_snapshot
    )
    profile.qualified = False
    with pytest.raises(ValueError):
        select_parameters(diagnosis(scan, "restore_snapshot", "update_failure"), scan, profile)
