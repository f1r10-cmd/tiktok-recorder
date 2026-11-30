"""Authentication helpers: password hashing (scrypt) and signed session tokens.

Uses only the standard library so the backend has no native build dependency
on Windows. Passwords are stored as ``scrypt$<salt>$<hash>`` and never logged.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_DKLEN
    )
    return "scrypt${}${}".format(
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, hash_b64 = stored.split("$", 2)
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    try:
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
    except Exception:
        return False
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=len(expected)
    )
    return hmac.compare_digest(digest, expected)


@dataclass
class SessionToken:
    username: str
    expires_at: int


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def create_token(username: str, secret: str, ttl_seconds: int) -> tuple[str, int]:
    expires_at = int(time.time()) + ttl_seconds
    payload = f"{username}:{expires_at}:{secrets.token_hex(8)}"
    signature = _sign(payload, secret)
    token = base64.urlsafe_b64encode(f"{payload}:{signature}".encode()).decode("ascii")
    return token, expires_at


def decode_token(token: str, secret: str) -> SessionToken | None:
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        username, expires_str, nonce, signature = raw.split(":", 3)
    except Exception:
        return None
    payload = f"{username}:{expires_str}:{nonce}"
    if not hmac.compare_digest(_sign(payload, secret), signature):
        return None
    try:
        expires_at = int(expires_str)
    except ValueError:
        return None
    if expires_at < int(time.time()):
        return None
    return SessionToken(username=username, expires_at=expires_at)
