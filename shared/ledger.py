"""Host-side operation ledger: committed intent precedes any side effect."""

import json
import sqlite3
import threading
import time
from pathlib import Path

from shared.contracts import Job, JobResult


class Ledger:
    def __init__(self, path: Path, recover_running: bool = False):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, device TEXT, session TEXT, payload TEXT,
            status TEXT, result TEXT, updated REAL);
          CREATE TABLE IF NOT EXISTS grants (id TEXT PRIMARY KEY, operation TEXT);
          CREATE TABLE IF NOT EXISTS sessions (device TEXT PRIMARY KEY, id TEXT, online REAL);
          CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, at REAL, kind TEXT, detail TEXT);
        """)
        if recover_running:
            self.db.execute(
                "UPDATE jobs SET status='uncertain' WHERE status='running' AND result IS NULL"
            )
        self.db.commit()
        self.lock = threading.RLock()

    def audit(self, kind: str, detail: dict):
        self.db.execute(
            "INSERT INTO audit(at,kind,detail) VALUES (?,?,?)",
            (time.time(), kind, json.dumps(detail)),
        )

    def submit(self, job: Job):
        payload = job.model_dump_json()
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT payload FROM jobs WHERE id=?", (str(job.operation_id),)
            ).fetchone()
            if row:
                if row[0] != payload:
                    raise ValueError("Operation ID already bound to a different request")
                return
            active = self.db.execute(
                "SELECT id FROM jobs WHERE device=? AND status IN ('queued','running','uncertain')",
                (str(job.device_id),),
            ).fetchone()
            if active:
                raise ValueError(
                    "Device already has an active or uncertain operation; reconcile first"
                )
            if job.grant:
                try:
                    self.db.execute(
                        "INSERT INTO grants VALUES (?,?)",
                        (str(job.grant.approval_id), str(job.operation_id)),
                    )
                except sqlite3.IntegrityError:
                    raise ValueError("Approval already consumed") from None
            self.db.execute(
                "INSERT INTO jobs VALUES (?,?,?,?,?,?,?)",
                (
                    str(job.operation_id),
                    str(job.device_id),
                    str(job.session_id),
                    payload,
                    "queued",
                    None,
                    time.time(),
                ),
            )
            self.audit(
                "job_submitted",
                {"operation_id": str(job.operation_id), "tool": job.tool.value},
            )

    def get(self, operation_id: str):
        with self.lock:
            row = self.db.execute("SELECT * FROM jobs WHERE id=?", (operation_id,)).fetchone()
            if not row:
                return None
            return {
                "job": json.loads(row["payload"]),
                "status": row["status"],
                "result": json.loads(row["result"]) if row["result"] else None,
                "updated": row["updated"],
            }

    def claim(self, device: str, session: str, host: bool = False):
        with self.lock, self.db:
            rows = self.db.execute(
                "SELECT * FROM jobs WHERE device=? AND session=? AND status='queued' ORDER BY updated",
                (device, session),
            ).fetchall()
            for row in rows:
                job = Job.model_validate_json(row["payload"])
                is_host = job.tool.value in ("boot_recovery", "restore_snapshot")
                if is_host != host:
                    continue
                self.db.execute(
                    "UPDATE jobs SET status='running',updated=? WHERE id=?",
                    (time.time(), row["id"]),
                )
                self.audit("job_claimed", {"operation_id": row["id"]})
                return job
            return None

    def complete(self, result: JobResult):
        with self.lock, self.db:
            row = self.db.execute(
                "SELECT status,session,result FROM jobs WHERE id=?",
                (str(result.operation_id),),
            ).fetchone()
            if row and row["result"] == result.model_dump_json():
                return  # Result delivery acknowledgement may have been lost.
            if (
                not row
                or row["session"] != str(result.session_id)
                or row["status"] not in ("running", "uncertain")
            ):
                raise ValueError("Result does not match an outstanding operation")
            self.db.execute(
                "UPDATE jobs SET status=?,result=?,updated=? WHERE id=?",
                (
                    result.status,
                    result.model_dump_json(),
                    time.time(),
                    str(result.operation_id),
                ),
            )
            self.audit(
                "job_result",
                {"operation_id": str(result.operation_id), "status": result.status},
            )

    def session(self, device: str):
        with self.lock:
            row = self.db.execute("SELECT * FROM sessions WHERE device=?", (device,)).fetchone()
            return dict(row) if row else None

    def open_session(self, device: str, session: str):
        with self.lock, self.db:
            existing = self.session(device)
            if existing and existing["id"] != session:
                self.db.execute(
                    "UPDATE jobs SET status='uncertain' WHERE device=? AND status IN ('queued','running')",
                    (device,),
                )
            self.db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,0)", (device, session))
            self.audit("session_opened", {"device_id": device, "session_id": session})

    def touch(self, device: str, session: str):
        with self.lock, self.db:
            if not self.session(device) or self.session(device)["id"] != session:
                raise ValueError("Inactive recovery session")
            self.db.execute("UPDATE sessions SET online=? WHERE device=?", (time.time(), device))

    def close_session(self, device: str):
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE device=?", (device,))
            self.audit("session_closed", {"device_id": device})

    def host_jobs(self):
        with self.lock:
            return [
                (r["device"], r["session"])
                for r in self.db.execute(
                    "SELECT DISTINCT device,session FROM jobs WHERE status='queued'"
                )
            ]
