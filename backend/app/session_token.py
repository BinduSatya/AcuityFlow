"""Self-contained, signed AcuityFlow browser credentials.

This is a fixed-format HMAC token, not an OAuth or GitHub token. The signature prevents
clients from changing role or identity claims. No per-session row is required.
"""

import base64
import binascii
import hashlib
import hmac
import json
from datetime import UTC, datetime

from fastapi import HTTPException

from .security import token_digest

VERSION = "v1"
MAX_TOKEN_LENGTH = 4096
CLAIMS = {
    "userId": str,
    "employeeId": str,
    "organisationId": str,
    "membershipId": str,
    "role": str,
    "email": str,
    "name": str,
    "authVersion": int,
    "csrfDigest": str,
    "iat": int,
    "exp": int,
}


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def issue_session(claims: dict, csrf_token: str, signing_secret: str, ttl_minutes: int) -> str:
    if len(signing_secret) < 32:
        raise RuntimeError("SESSION_SIGNING_SECRET must contain at least 32 characters")
    issued_at = int(datetime.now(UTC).timestamp())
    payload = {
        **claims,
        "csrfDigest": token_digest(csrf_token),
        "iat": issued_at,
        "exp": issued_at + ttl_minutes * 60,
    }
    body = _encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signed = f"{VERSION}.{body}"
    signature = _encode(hmac.new(signing_secret.encode(), signed.encode(), hashlib.sha256).digest())
    return f"{signed}.{signature}"


def read_session(session_token: str | None, signing_secret: str) -> dict:
    if not session_token:
        raise HTTPException(401, "Authentication required")
    if len(session_token) > MAX_TOKEN_LENGTH or len(signing_secret) < 32:
        raise HTTPException(401, "Invalid session")
    try:
        version, body, signature = session_token.split(".")
        if version != VERSION or not body or not signature:
            raise ValueError("Invalid token format")
        expected = hmac.new(
            signing_secret.encode(), f"{version}.{body}".encode(), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(_decode(signature), expected):
            raise ValueError("Invalid signature")
        payload = json.loads(_decode(body))
        if not isinstance(payload, dict) or any(
            type(payload.get(key)) is not kind for key, kind in CLAIMS.items()
        ):
            raise ValueError("Invalid claims")
        if any(not payload[key] for key in CLAIMS if CLAIMS[key] is str):
            raise ValueError("Empty claim")
        current = int(datetime.now(UTC).timestamp())
        if payload["iat"] > current + 60 or payload["exp"] <= current:
            raise ValueError("Expired session")
        if payload["exp"] <= payload["iat"] or payload["exp"] - payload["iat"] > 480 * 60:
            raise ValueError("Invalid expiry")
        if payload["role"] not in {"ADMIN", "MANAGER", "CONTRIBUTOR"}:
            raise ValueError("Invalid role")
        return payload
    except (ValueError, TypeError, UnicodeDecodeError, binascii.Error) as exc:
        raise HTTPException(401, "Invalid or expired session") from exc
