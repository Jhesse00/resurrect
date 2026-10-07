import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
from uuid import UUID

from recovery_agent.runtime import probe
from recovery_agent.tools import RecoveryTools
from shared.artifacts import upload
from shared.client import SignedClient
from shared.contracts import Job, JobResult, Profile, RecoveryHello, Tool
from shared.ledger import Ledger
from shared.security import verify_grant


async def run(config: dict):
    if (
        os.environ.get("SystemDrive", "").upper() != "X:"
        or not Path("X:/Windows/System32/wpeutil.exe").exists()
    ):
        raise RuntimeError("The recovery agent must execute inside qualified WinPE")
    log_dir = Path(config["log_dir"])
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "runtime-startup.log").write_text(json.dumps(probe(), indent=2), encoding="utf-8")
    client = SignedClient(
        config["bridge_url"],
        config["key_id"],
        config["secret"],
        config["ca_file"],
        config.get("client_cert"),
        config.get("client_key"),
    )
    ledger = Ledger(Path(config["log_dir"]) / "agent.sqlite", recover_running=True)
    device_id = UUID(config["device_id"])
    try:
        while True:
            try:
                active = await client.request("GET", f"/v1/agent/{device_id}/session")
                session_id = UUID(active["session_id"])
                profile = Profile.model_validate(active["profile"])
                if profile.device_id != device_id:
                    raise ValueError("Profile identity mismatch")
                hello = RecoveryHello(
                    device_id=device_id, session_id=session_id, agent_version="0.1.0"
                )
                await client.request("POST", "/v1/agent/hello", hello.model_dump(mode="json"))
                tools = RecoveryTools(profile, config)
                while True:
                    # Deliver durable pending results before fetching another operation.
                    with ledger.lock:
                        results = ledger.db.execute(
                            "SELECT result FROM jobs WHERE result IS NOT NULL AND status != 'delivered'"
                        ).fetchall()
                    for row in results:
                        result = JobResult.model_validate_json(row["result"])
                        for artifact in result.output.get("artifacts", []):
                            path = Path(config["log_dir"]) / artifact["name"]
                            with path.open("rb") as source:
                                if (
                                    hashlib.file_digest(source, "sha256").hexdigest()
                                    != artifact["sha256"]
                                ):
                                    raise ValueError(
                                        "Pending result artifact changed; manual evidence collection required"
                                    )
                            await upload(client, str(device_id), str(session_id), path)
                        await client.request(
                            "POST", "/v1/agent/result", result.model_dump(mode="json")
                        )
                        with ledger.lock, ledger.db:
                            ledger.db.execute(
                                "UPDATE jobs SET status='delivered' WHERE id=?",
                                (str(result.operation_id),),
                            )
                    value = await client.request("GET", f"/v1/agent/{device_id}/{session_id}/job")
                    if value["job"]:
                        job = Job.model_validate(value["job"])
                        if job.device_id != device_id or job.session_id != session_id:
                            raise ValueError("Job identity mismatch")
                        try:
                            if job.tool != Tool.SCAN:
                                if not profile.qualified:
                                    raise ValueError(
                                        "Unqualified profile cannot execute a mutation"
                                    )
                                if not job.grant:
                                    raise ValueError("Unsigned mutation rejected")
                                verify_grant(job.grant, config["grant_public_key"])
                                plan = job.grant.plan
                                if (
                                    plan.device_id != job.device_id
                                    or plan.session_id != job.session_id
                                    or plan.tool != job.tool
                                    or plan.parameters != job.parameters
                                ):
                                    raise ValueError("Job differs from human-approved plan")
                            ledger.submit(job)
                            existing = ledger.get(str(job.operation_id))
                            if existing["status"] != "queued":
                                raise ValueError(
                                    "Local operation already consumed; reconciliation required"
                                )
                            ledger.claim(str(device_id), str(session_id))
                            output = await asyncio.to_thread(tools.execute, job)
                            result = JobResult(
                                operation_id=job.operation_id,
                                session_id=session_id,
                                status="succeeded",
                                output=output,
                            )
                        except Exception as exc:
                            result = JobResult(
                                operation_id=job.operation_id,
                                session_id=session_id,
                                status="uncertain",
                                error=str(exc)[:4000],
                            )
                        artifacts = []
                        for path in Path(config["log_dir"]).glob("*.log"):
                            # startup.log is live and cannot be bound to an immutable result.
                            if path.name == "startup.log":
                                continue
                            with path.open("rb") as source:
                                digest = hashlib.file_digest(source, "sha256").hexdigest()
                            immutable = path.with_name(digest + ".artifact")
                            if not immutable.exists():
                                import shutil

                                shutil.copy2(path, immutable)
                            artifacts.append({"sha256": digest, "name": immutable.name})
                        result.output["artifacts"] = artifacts
                        if ledger.get(str(job.operation_id)):
                            ledger.complete(result)
                        else:
                            await client.request(
                                "POST",
                                "/v1/agent/result",
                                result.model_dump(mode="json"),
                            )
                    await asyncio.sleep(2)
            except Exception:
                logging.exception("Recovery agent connection or operation failed")
                await asyncio.sleep(5)
    finally:
        await client.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(
        run(
            json.loads(
                Path(
                    os.environ.get("RESURRECT_RECOVERY_CONFIG", "X:/Resurrect/recovery.json")
                ).read_text(encoding="utf-8-sig")
            )
        )
    )
