"""Observe and export a real incident. This command cannot approve or execute repairs."""

import argparse
import asyncio
import getpass
import hashlib
import json
import ssl
import time
from pathlib import Path
from uuid import UUID

import httpx


async def run(args):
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
        deadline = time.time() + args.timeout
        selected = None
        while time.time() < deadline:
            response = await client.get("/api/incidents")
            response.raise_for_status()
            selected = next((x for x in response.json() if x["id"] == str(args.incident_id)), None)
            if selected and (selected["closed_at"] or selected["outcome"] == "escalated"):
                break
            await asyncio.sleep(5)
        if not selected:
            raise SystemExit("No matching real incident was observed")
        response = await client.get(f"/api/incidents/{args.incident_id}")
        response.raise_for_status()
        bundle = response.json()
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
            selected["outcome"] == "verified_recovery"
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
        bundle["fault_proof"] = fault
        bundle["acceptance"] = {
            "passed": valid,
            "case": args.case,
            "exported_at": time.time(),
            "source": args.controller,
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
