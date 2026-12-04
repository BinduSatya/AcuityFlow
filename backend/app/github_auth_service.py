"""GitHub App user authorization for AcuityFlow sign-in and account linking."""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException

from .security import token_digest
from .services import find

FLOW_COOKIE = "af_github_flow"
FLOW_SECONDS = 600


def _encoded(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decoded(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def begin_flow(
    client_id: str, client_secret: str, callback_url: str, intent: str, session: str | None
):
    if not client_id or not client_secret or not callback_url:
        raise HTTPException(503, "GitHub sign-in is not configured")
    if intent not in {"login", "link"}:
        raise HTTPException(422, "Invalid GitHub authorization intent")
    if intent == "link" and not session:
        raise HTTPException(401, "Sign in to AcuityFlow before linking GitHub")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = _encoded(hashlib.sha256(verifier.encode()).digest())
    payload = {
        "state": state,
        "verifier": verifier,
        "intent": intent,
        "session_digest": token_digest(session) if intent == "link" else None,
        "issued_at": int(datetime.now(UTC).timestamp()),
    }
    encoded = _encoded(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(client_secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    authorization_url = "https://github.com/login/oauth/authorize?" + urlencode(
        {
            "client_id": client_id,
            "redirect_uri": callback_url,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "offline_access",
        }
    )
    return authorization_url, f"{encoded}.{signature}"


def read_flow(cookie: str | None, state: str | None, client_secret: str) -> dict:
    if not cookie or not state or not client_secret:
        raise HTTPException(400, "GitHub authorization expired; try again")
    try:
        encoded, signature = cookie.rsplit(".", 1)
        expected = hmac.new(client_secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError("Invalid signature")
        payload = json.loads(_decoded(encoded))
        age = int(datetime.now(UTC).timestamp()) - payload["issued_at"]
        if not 0 <= age <= FLOW_SECONDS or not hmac.compare_digest(payload["state"], state):
            raise ValueError("Expired or mismatched state")
        if payload["intent"] not in {"login", "link"} or not payload["verifier"]:
            raise ValueError("Invalid flow")
        return payload
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, binascii.Error) as exc:
        raise HTTPException(400, "GitHub authorization expired; try again") from exc


def exchange_user(
    code: str,
    verifier: str,
    client_id: str,
    client_secret: str,
    callback_url: str,
    transport: httpx.BaseTransport | None = None,
):
    """Exchange a one-use code and return identity plus delegated credentials."""
    try:
        with httpx.Client(timeout=15, transport=transport) as client:
            response = client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                    "redirect_uri": callback_url,
                    "code_verifier": verifier,
                },
            )
            response.raise_for_status()
            credentials = response.json()
            access_token = credentials.get("access_token")
            if not access_token:
                raise ValueError("Missing GitHub access token")
            user_response = client.get(
                "https://api.github.com/user",
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {access_token}",
                    "User-Agent": "AcuityFlow-Backend",
                },
            )
            user_response.raise_for_status()
            user = user_response.json()
            if not isinstance(user.get("id"), int) or not user.get("login"):
                raise ValueError("Invalid GitHub user")
            return {
                "id": str(user["id"]),
                "login": user["login"],
                "access_token": access_token,
                "refresh_token": credentials.get("refresh_token"),
                "expires_in": credentials.get("expires_in"),
                "refresh_token_expires_in": credentials.get("refresh_token_expires_in"),
            }
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise HTTPException(502, "Could not verify GitHub account") from exc


def link_user(store, user_id: str, github_id: str, github_login: str) -> None:
    with store.transaction() as tables:
        user = find(tables["users"], user_id)
        if not user or user["status"] != "ACTIVE":
            raise HTTPException(401, "AcuityFlow account inactive")
        if any(
            row["id"] != user_id and row.get("github_user_id") == github_id
            for row in tables["users"]
        ):
            raise HTTPException(409, "GitHub account is already linked")
        if user.get("github_user_id") not in {None, github_id}:
            raise HTTPException(409, "A different GitHub account is already linked")
        user["github_user_id"] = github_id
        user["github_login"] = github_login


def linked_user_id(store, github_id: str) -> str:
    tables = store.snapshot()["tables"]
    user = next((row for row in tables["users"] if row.get("github_user_id") == github_id), None)
    if not user:
        raise HTTPException(403, "Link GitHub from your AcuityFlow account before signing in")
    return user["id"]
