from uuid import uuid4

import pytest

from scripts.qualification import validate_runtime_evidence
from shared.contracts import Finding, Scan


@pytest.mark.parametrize("scope", ["WINDOWS_HOST_PACKAGING_ONLY", "WINPE_RUNTIME"])
def test_host_packaging_cannot_satisfy_winpe_qualification(scope):
    scan = Scan(
        device_id=uuid4(),
        session_id=uuid4(),
        compatible=True,
        findings=[
            Finding(
                id=uuid4(),
                category="identity",
                collector="fixture",
                collected_at=1,
                observed={
                    "recovery_runtime": {
                        "scope": scope,
                        "python": "3.12.10",
                        "architecture": "x64",
                        "checks": [
                            "native_imports",
                            "typed_contract",
                            "ed25519",
                            "sqlite_transaction",
                            "tls_context",
                        ],
                    }
                },
            )
        ],
    )
    if scope == "WINPE_RUNTIME":
        validate_runtime_evidence(scan)
    else:
        with pytest.raises(ValueError, match="Actual WinPE"):
            validate_runtime_evidence(scan)
