"""Canonical HMAC transport and separately signed execution grants."""

import hashlib
import hmac
import ipaddress
import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from shared.contracts import ExecutionGrant


def canonical(method: str, target: str, timestamp: str, nonce: str, body: bytes) -> bytes:
    return "\n".join(
        (method.upper(), target, timestamp, nonce, hashlib.sha256(body).hexdigest())
    ).encode()


def signed_headers(key_id: str, secret: str, method: str, target: str, body: bytes) -> dict:
    timestamp, nonce = str(int(time.time())), secrets.token_hex(16)
    signature = hmac.new(
        secret.encode(),
        canonical(method, target, timestamp, nonce, body),
        hashlib.sha256,
    ).hexdigest()
    return {
        "X-Key-Id": key_id,
        "X-Timestamp": timestamp,
        "X-Nonce": nonce,
        "X-Signature": signature,
        "Content-Type": "application/json",
    }


def grant_signature(grant: ExecutionGrant, secret: str) -> str:
    value = grant.model_dump(mode="json", exclude={"signature"})
    body = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    private = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(secret.encode()).digest())
    return private.sign(body).hex()


def grant_public_key(secret: str) -> str:
    private = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(secret.encode()).digest())
    return (
        private.public_key()
        .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        .hex()
    )


def verify_grant(grant: ExecutionGrant, public_key: str):
    if grant.expires_at < time.time():
        raise ValueError("Invalid or expired execution grant")
    value = grant.model_dump(mode="json", exclude={"signature"})
    body = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(
            bytes.fromhex(grant.signature), body
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("Invalid execution grant") from exc


class ReplayStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS nonces (key_id TEXT, nonce TEXT, expires REAL, PRIMARY KEY(key_id,nonce))"
        )
        self.db.commit()
        self.lock = threading.Lock()

    def consume(self, key_id: str, nonce: str):
        with self.lock, self.db:
            self.db.execute("DELETE FROM nonces WHERE expires < ?", (time.time(),))
            try:
                self.db.execute(
                    "INSERT INTO nonces VALUES (?,?,?)",
                    (key_id, nonce, time.time() + 120),
                )
            except sqlite3.IntegrityError:
                raise HTTPException(401, "Replayed request") from None


class TransportMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        keys: dict,
        replay: ReplayStore,
        networks: list[str],
        public_prefixes=(),
    ):
        super().__init__(app)
        self.keys, self.replay = keys, replay
        self.networks = [ipaddress.ip_network(x) for x in networks]
        self.public_prefixes = public_prefixes
        self.rates: dict[str, tuple[float, int]] = {}

    async def dispatch(self, request: Request, call_next):
        try:
            if request.url.scheme != "https":
                raise HTTPException(400, "HTTPS required")
            peer = request.client.host if request.client else ""
            try:
                address = ipaddress.ip_address(peer)
            except ValueError:
                raise HTTPException(403, "Invalid peer address") from None
            if not any(address in network for network in self.networks):
                raise HTTPException(403, "Peer not allowed")
            bucket = peer + (
                ":login" if request.method == "POST" and request.url.path == "/api/session" else ""
            )
            limit = 10 if bucket.endswith(":login") else 180
            window, count = self.rates.get(bucket, (time.monotonic(), 0))
            if time.monotonic() - window > 60:
                window, count = time.monotonic(), 0
            if count >= limit:
                raise HTTPException(429, "Rate limit exceeded")
            self.rates[bucket] = (window, count + 1)
            if len(self.rates) > 10000:
                self.rates = {k: v for k, v in self.rates.items() if time.monotonic() - v[0] < 60}
            chunks = []
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 1024 * 1024:
                    raise HTTPException(413, "Payload too large")
                chunks.append(chunk)
            body = b"".join(chunks)
            request._body = body  # Starlette CachedRequest replays this bounded body downstream.
            if not request.url.path.startswith("/v1/") and any(
                request.url.path.startswith(prefix) for prefix in self.public_prefixes
            ):
                return await call_next(request)
            key_id = request.headers.get("x-key-id", "")
            credential = self.keys.get(key_id)
            if not credential:
                raise HTTPException(401, "Unknown credential")
            timestamp, nonce = (
                request.headers.get("x-timestamp", ""),
                request.headers.get("x-nonce", ""),
            )
            try:
                if abs(time.time() - int(timestamp)) > 60 or len(nonce) != 32:
                    raise ValueError()
            except ValueError:
                raise HTTPException(401, "Invalid timestamp or nonce") from None
            target = request.scope["raw_path"].decode("ascii")
            if request.scope.get("query_string"):
                target += "?" + request.scope["query_string"].decode("ascii")
            expected = hmac.new(
                credential["secret"].encode(),
                canonical(request.method, target, timestamp, nonce, body),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(expected, request.headers.get("x-signature", "")):
                raise HTTPException(401, "Invalid signature")
            self.replay.consume(key_id, nonce)
            request.state.credential = credential
            request.state.key_id = key_id
            return await call_next(request)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


def require_role(request: Request, role: str, device_id: str | None = None):
    credential = request.state.credential
    if credential.get("role") != role or (device_id and credential.get("device_id") != device_id):
        raise HTTPException(403, "Credential scope mismatch")
