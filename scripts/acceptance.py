"""Observe and export a real incident. This command cannot approve or execute repairs."""

import argparse
import asyncio
import getpass
import hashlib
import json
import re
import ssl
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from shared.artifacts import MAX_SIZE


async def observe_incident(client, incident_id, timeout, poll_interval=5):
    """Read the requested durable record, including incidents outside the recent list."""
    deadline = time.monotonic() + timeout
    while True:
        response = await client.get(f"/api/incidents/{incident_id}")
        response.raise_for_status()
        bundle = response.json()
        selected = bundle["incident"]
        if selected["id"] != str(incident_id):
            raise ValueError("Controller returned a different incident")
        if selected["closed_at"] is not None or selected["outcome"] == "escalated":
            return bundle, True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return bundle, False
        await asyncio.sleep(min(poll_interval, remaining))


async def export_artifacts(client, incident_id, events, output):
    """Retain incident-bound logs using digests as filenames, never supplied paths."""
    digests = set()
    for event in events:
        if event["kind"] == "artifacts_collected":
            for artifact in event["payload"]["artifacts"]:
                digest = artifact["sha256"]
                if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise ValueError("Invalid incident artifact digest")
                digests.add(digest)
    directory = output / "artifacts"
    directory.mkdir()
    results = []
    for digest in sorted(digests):
        target = directory / f"{digest}.log"
        temporary = target.with_suffix(".partial")
        try:
            size = 0
            hasher = hashlib.sha256()
            async with client.stream(
                "GET", f"/api/incidents/{incident_id}/artifacts/{digest}"
            ) as response:
                response.raise_for_status()
                with temporary.open("wb") as destination:
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > MAX_SIZE:
                            raise ValueError("Incident artifact exceeds size bound")
                        hasher.update(chunk)
                        destination.write(chunk)
            if hasher.hexdigest() != digest:
                raise ValueError("Incident artifact hash mismatch")
            temporary.replace(target)
            results.append({"sha256": digest, "bytes": size, "verified": True})
        except (httpx.HTTPError, ValueError, OSError) as error:
            temporary.unlink(missing_ok=True)
            # Save a bounded reason rather than response bodies or credential-bearing URLs.
            results.append({"sha256": digest, "verified": False, "error": type(error).__name__})
    return results


async def run(args):
    origin = urlsplit(args.controller)
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username
        or origin.password
        or origin.query
        or origin.fragment
        or origin.path not in ("", "/")
    ):
        raise SystemExit("Controller must be an HTTPS origin without credentials or a path")
    if args.output.exists():
        raise SystemExit("Output exists; each run needs a separate evidence directory")
    context = ssl.create_default_context(cafile=args.ca)
    if args.client_cert:
        context.load_cert_chain(args.client_cert, args.client_key)
    async with httpx.AsyncClient(
        base_url=args.controller,
        verify=context,
        timeout=30,
        follow_redirects=False,
        trust_env=False,
        headers={"Origin": args.controller},
    ) as client:
        password = getpass.getpass("Dashboard password: ")
        response = await client.post(
            "/api/session", json={"username": args.username, "password": password}
        )
        response.raise_for_status()
        bundle, terminal = await observe_incident(client, args.incident_id, args.timeout)
        selected = bundle["incident"]
        transitions = [
            x["payload"]["to"] for x in bundle["events"] if x["kind"] == "state_transition"
        ]
        kinds = {x["kind"] for x in bundle["events"]}
        fault = json.loads(args.fault_proof.read_text())
        repairs = [x for x in bundle["events"] if x["kind"] == "operation_result"]
        approved = [x for x in bundle["approvals"] if x["decision"] == "approved"]
        expected_tool = {
            "bcd": {"repair_bcd"},
            "system_file": {"offline_system_repair"},
            "update": {"rollback_update", "restore_snapshot"},
        }[args.case]
        valid = (
            terminal
            and selected["closed_at"] is not None
            and selected["outcome"] == "verified_recovery"
            and selected["verify_count"] >= 6
            and transitions.count("AWAITING_APPROVAL") == 2
            and {"RECOVERY_BOOT", "RECOVERING", "REBOOTING", "VERIFYING", "HEALTHY"}
            <= set(transitions)
            and {
                "offline_diagnostics",
                "approval_decided",
                "operation_result",
                "incident_closed",
            }
            <= kinds
            and fault["device_id"] == selected["device_id"]
            and fault["case"] == args.case
            and fault["original_sha256"] != fault["damaged_sha256"]
            and "manual_reconciliation" not in kinds
            and len(approved) == 2
            and any(a["plan"]["tool"] == "boot_recovery" for a in approved)
            and any(a["plan"]["tool"] in expected_tool for a in approved)
            and bool(repairs)
            and all(event["payload"]["status"] == "succeeded" for event in repairs)
        )
        args.output.mkdir(parents=True)
        artifacts = await export_artifacts(client, args.incident_id, bundle["events"], args.output)
        valid = valid and bool(artifacts) and all(item["verified"] for item in artifacts)
        bundle["exported_artifacts"] = artifacts
        bundle["fault_proof"] = fault
        bundle["acceptance"] = {
            "passed": valid,
            "case": args.case,
            "exported_at": time.time(),
            "source": args.controller,
            "observation_timed_out": not terminal,
            "note": "Requires review against qualified lab manifest",
        }
        body = json.dumps(bundle, indent=2).encode()
        (args.output / "incident.json").write_bytes(body)
        (args.output / "sha256.txt").write_text(hashlib.sha256(body).hexdigest() + "\n")
        print(f"Acceptance {'PASS' if valid else 'FAIL'}; evidence: {args.output}")
        if not valid:
            raise SystemExit(2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", required=True)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--client-cert")
    parser.add_argument("--client-key")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--incident-id", type=UUID, required=True)
    parser.add_argument("--case", choices=["bcd", "system_file", "update"], required=True)
    parser.add_argument("--fault-proof", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=2400)
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
