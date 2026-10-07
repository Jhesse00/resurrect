import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import HTTPException, Request


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return salt + ":" + digest


def password_valid(password: str, expected: str) -> bool:
    try:
        salt, _ = expected.split(":")
        return hmac.compare_digest(password_hash(password, salt), expected)
    except ValueError:
        return False


def issue_cookie(username: str, secret: str) -> str:
    value = base64.urlsafe_b64encode(
        json.dumps({"username": username, "expires": time.time() + 3600}).encode()
    ).decode()
    return value + "." + hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def read_cookie(value: str, settings):
    try:
        body, signature = value.split(".")
        if not hmac.compare_digest(
            signature,
            hmac.new(settings.session_secret.encode(), body.encode(), hashlib.sha256).hexdigest(),
        ):
            raise ValueError()
        identity = json.loads(base64.urlsafe_b64decode(body))
        if identity["expires"] < time.time() or identity["username"] not in settings.users:
            raise ValueError()
        return {
            "username": identity["username"],
            "role": settings.users[identity["username"]]["role"],
        }
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, "Login required") from None


def identity(request: Request, settings, roles=("administrator", "operator", "viewer")):
    who = read_cookie(request.cookies.get("resurrect_session", ""), settings)
    if who["role"] not in roles:
        raise HTTPException(403, "Role cannot perform this operation")
    if request.method not in ("GET", "HEAD") and request.headers.get("origin") != settings.origin:
        raise HTTPException(403, "Origin mismatch")
    return who
