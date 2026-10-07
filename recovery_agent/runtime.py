"""Read-only runtime qualification; host checks never prove WinPE compatibility."""

import importlib.metadata
import json
import os
import platform
import sqlite3
import ssl
import struct
import sys
from pathlib import Path
from uuid import uuid4


def probe() -> dict:
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
        raise RuntimeError("Recovery packaging requires Windows x64 Python 3.12")

    # Exercise native modules, imports, validation and approval cryptography.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    import recovery_agent.tools  # noqa: F401
    import shared.client  # noqa: F401
    import shared.ledger  # noqa: F401
    from shared.contracts import Job, Tool

    job = Job(operation_id=uuid4(), device_id=uuid4(), session_id=uuid4(), tool=Tool.SCAN)
    if Job.model_validate_json(job.model_dump_json()) != job:
        raise RuntimeError("Runtime contract roundtrip failed")
    signing_key = Ed25519PrivateKey.generate()
    message = b"resurrect-runtime-probe"
    signing_key.public_key().verify(signing_key.sign(message), message)
    with sqlite3.connect(":memory:") as database:
        database.execute("CREATE TABLE probe (value TEXT NOT NULL)")
        database.execute("INSERT INTO probe VALUES (?)", ("runtime-probe",))
        database.commit()
        if database.execute("SELECT value FROM probe").fetchone()[0] != "runtime-probe":
            raise RuntimeError("SQLite runtime probe failed")
    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    winpe = (
        os.environ.get("SystemDrive", "").upper() == "X:"
        and Path("X:/Windows/System32/wpeutil.exe").is_file()
    )
    return {
        "scope": "WINPE_RUNTIME" if winpe else "WINDOWS_HOST_PACKAGING_ONLY",
        "python": platform.python_version(),
        "architecture": "x64",
        "openssl": ssl.OPENSSL_VERSION,
        "sqlite": sqlite3.sqlite_version,
        "dependencies": {
            name: importlib.metadata.version(name)
            for name in ("pydantic", "pydantic_core", "cryptography", "httpx", "python-registry")
        },
        "checks": [
            "native_imports",
            "typed_contract",
            "ed25519",
            "sqlite_transaction",
            "tls_context",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2))
