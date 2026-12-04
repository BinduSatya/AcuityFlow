"""Organisation-level GitHub App JWT and installation token management."""

import base64
import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import HTTPException

from .config import Settings

GITHUB_API_ROOT = "https://api.github.com"
_REFRESH_BUFFER_SECONDS = 120
_CACHE_LOCK = threading.Lock()
_TOKEN_CACHE: dict[tuple[str, int], tuple[str, float]] = {}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _github_headers(bearer: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {bearer}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "AcuityFlow-Backend",
    }


def _client(bearer: str, transport=None) -> httpx.Client:
    kwargs: dict = {
        "base_url": GITHUB_API_ROOT,
        "timeout": 15,
        "headers": _github_headers(bearer),
    }
    if transport is not None:
        kwargs["transport"] = transport
    return httpx.Client(**kwargs)


def app_configured(settings: Settings) -> bool:
    """Return True when a GitHub App ID and private key are configured."""
    if not settings.github_app_id:
        return False
    if settings.github_private_key:
        return True
    if settings.github_private_key_path:
        return settings.absolute(Path(settings.github_private_key_path)).is_file()
    return False


def load_private_key(settings: Settings):
    """Load the GitHub App RSA private key from settings or PEM file."""
    pem_text = ""
    if settings.github_private_key:
        pem_text = settings.github_private_key.replace("\\n", "\n")
    elif settings.github_private_key_path:
        key_path = settings.absolute(Path(settings.github_private_key_path))
        if not key_path.is_file():
            raise HTTPException(503, "GitHub App private key file not found")
        try:
            pem_text = key_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise HTTPException(503, "Unable to read GitHub App private key file") from exc
    if not pem_text.strip():
        raise HTTPException(503, "GitHub App private key is not configured")
    try:
        return load_pem_private_key(pem_text.encode("utf-8"), password=None)
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "GitHub App private key is invalid") from exc


def app_jwt(settings: Settings) -> str:
    """Create a short-lived RS256 JWT for GitHub App authentication."""
    if not settings.github_app_id:
        raise HTTPException(503, "GitHub App ID is not configured")
    private_key = load_private_key(settings)
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(
        json.dumps(
            {"iat": now - 120, "exp": now + 300, "iss": str(settings.github_app_id)},
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{payload}.{_b64url(signature)}"


def find_installation_id(
    settings: Settings, *, owner: str | None = None, transport=None
) -> int:
    """Resolve the GitHub App installation ID for the configured organisation or owner."""
    if settings.github_installation_id is not None:
        return int(settings.github_installation_id)
    jwt_token = app_jwt(settings)
    try:
        with _client(jwt_token, transport=transport) as client:
            response = client.get("/app/installations", params={"per_page": 100})
    except httpx.RequestError as exc:
        raise HTTPException(502, "GitHub App installation lookup failed") from exc
    if not response.is_success:
        raise HTTPException(502, "GitHub App installation lookup failed")
    try:
        installations = response.json()
    except ValueError as exc:
        raise HTTPException(502, "Invalid GitHub App installation response") from exc
    if not isinstance(installations, list) or not installations:
        raise HTTPException(503, "No GitHub App installations found")

    target = (owner or settings.github_org or "").strip()
    if target:
        matched = next(
            (
                inst
                for inst in installations
                if isinstance(inst, dict)
                and ((inst.get("account") or {}).get("login") or "").casefold()
                == target.casefold()
            ),
            None,
        )
        if matched and isinstance(matched.get("id"), int):
            return matched["id"]
        raise HTTPException(503, f"No GitHub App installation found for {target}")

    org_inst = next(
        (
            inst
            for inst in installations
            if isinstance(inst, dict)
            and (inst.get("account") or {}).get("type") == "Organization"
            and isinstance(inst.get("id"), int)
        ),
        None,
    )
    if org_inst:
        return org_inst["id"]
    first = next(
        (inst for inst in installations if isinstance(inst, dict) and isinstance(inst.get("id"), int)),
        None,
    )
    if not first:
        raise HTTPException(503, "No valid GitHub App installation found")
    return first["id"]


def installation_token(
    settings: Settings,
    *,
    owner: str | None = None,
    installation_id: int | None = None,
    transport=None,
) -> str:
    """Return a cached or freshly minted GitHub App installation access token."""
    inst_id = (
        installation_id
        if installation_id is not None
        else find_installation_id(settings, owner=owner, transport=transport)
    )
    cache_key = (str(settings.github_app_id), inst_id)
    now = time.time()
    if transport is None:
        with _CACHE_LOCK:
            cached = _TOKEN_CACHE.get(cache_key)
            if cached and cached[1] - _REFRESH_BUFFER_SECONDS > now:
                return cached[0]

    jwt_token = app_jwt(settings)
    try:
        with _client(jwt_token, transport=transport) as client:
            response = client.post(f"/app/installations/{inst_id}/access_tokens")
    except httpx.RequestError as exc:
        raise HTTPException(502, "GitHub installation token request failed") from exc
    if not response.is_success:
        raise HTTPException(502, "GitHub installation token request failed")
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(502, "Invalid GitHub installation token response") from exc
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(502, "GitHub installation token missing from response")

    expires_at = datetime.now(UTC).timestamp() + 3600
    expires_raw = data.get("expires_at")
    if isinstance(expires_raw, str) and expires_raw:
        try:
            expires_at = datetime.fromisoformat(expires_raw).timestamp()
        except ValueError:
            pass

    if transport is None:
        with _CACHE_LOCK:
            _TOKEN_CACHE[cache_key] = (token, expires_at)
    return token


def resolve_github_token(
    settings: Settings,
    *,
    owner: str | None = None,
    installation_id: int | None = None,
    transport=None,
) -> str:
    """Resolve an installation token when GitHub App is configured, else fallback to PAT."""
    if app_configured(settings):
        return installation_token(
            settings, owner=owner, installation_id=installation_id, transport=transport
        )
    return settings.github_token


def list_org_repositories(
    settings: Settings, *, installation_id: int | None = None, transport=None
) -> list[dict]:
    """List repositories accessible to the GitHub App installation."""
    inst_id = (
        installation_id
        if installation_id is not None
        else find_installation_id(settings, transport=transport)
    )
    token = installation_token(settings, installation_id=inst_id, transport=transport)
    repositories: list[dict] = []
    with _client(token, transport=transport) as client:
        for page in range(1, 101):
            try:
                response = client.get(
                    "/installation/repositories", params={"per_page": 100, "page": page}
                )
            except httpx.RequestError as exc:
                raise HTTPException(502, "GitHub repository listing failed") from exc
            if not response.is_success:
                raise HTTPException(502, "GitHub repository listing failed")
            try:
                data = response.json()
            except ValueError as exc:
                raise HTTPException(502, "Invalid GitHub repository listing response") from exc
            batch = data.get("repositories") if isinstance(data, dict) else None
            if not isinstance(batch, list):
                raise HTTPException(502, "Invalid GitHub repository listing response")
            for repo in batch:
                if not isinstance(repo, dict):
                    continue
                if isinstance(repo.get("id"), int) and isinstance(repo.get("full_name"), str):
                    repositories.append(
                        {
                            "id": repo["id"],
                            "fullName": repo["full_name"],
                            "name": repo.get("name"),
                            "owner": (repo.get("owner") or {}).get("login"),
                            "url": repo.get("html_url"),
                            "private": repo.get("private", False),
                            "defaultBranch": repo.get("default_branch"),
                            "installationId": inst_id,
                        }
                    )
            if len(batch) < 100:
                return repositories
    raise HTTPException(422, "Too many GitHub installation repositories")
