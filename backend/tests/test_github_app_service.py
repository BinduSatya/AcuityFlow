"""Tests for organisation-level GitHub App JWT, installation auth, and repository listing."""

import base64
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import HTTPException

from app import github_app_service
from app.config import Settings
from app.github_app_service import (
    app_configured,
    app_jwt,
    find_installation_id,
    installation_token,
    list_org_repositories,
    load_private_key,
    resolve_github_token,
)


def _generate_rsa_pem() -> tuple[rsa.RSAPrivateKey, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    return key, pem


def _b64url_decode(segment: str) -> bytes:
    padded = segment + "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def test_app_jwt_rs256_signature_and_key_loading(tmp_path):
    private_key, pem = _generate_rsa_pem()
    escaped_pem = pem.replace("\n", "\\n")

    settings_env = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key=escaped_pem,
    )
    assert app_configured(settings_env) is True
    token = app_jwt(settings_env)

    header_b64, payload_b64, sig_b64 = token.split(".")
    header = json.loads(_b64url_decode(header_b64))
    payload = json.loads(_b64url_decode(payload_b64))
    assert header == {"alg": "RS256", "typ": "JWT"}
    assert payload["iss"] == "6060157"
    assert payload["exp"] - payload["iat"] == 420

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    private_key.public_key().verify(
        _b64url_decode(sig_b64),
        signing_input,
        padding.PKCS1v15(),
        hashes.SHA256(),
    )

    key_file = tmp_path / "app.private-key.pem"
    key_file.write_text(pem, encoding="utf-8")
    settings_file = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key_path=str(key_file),
    )
    assert app_configured(settings_file) is True
    assert load_private_key(settings_file) is not None


def test_find_installation_id_resolution():
    _, pem = _generate_rsa_pem()

    configured = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key=pem,
        github_installation_id=98765,
    )
    assert find_installation_id(configured) == 98765

    installations = [
        {"id": 11, "account": {"login": "octocat", "type": "User"}},
        {"id": 22, "account": {"login": "BizAcuity", "type": "Organization"}},
        {"id": 33, "account": {"login": "PartnerOrg", "type": "Organization"}},
    ]
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=installations))

    base = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key=pem,
    )
    assert find_installation_id(base, transport=transport) == 22
    assert find_installation_id(base, owner="partnerorg", transport=transport) == 33

    org_settings = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key=pem,
        github_org="partnerorg",
    )
    assert find_installation_id(org_settings, transport=transport) == 33

    with pytest.raises(HTTPException) as missing:
        find_installation_id(base, owner="nonexistent", transport=transport)
    assert missing.value.status_code == 503


def test_installation_token_caching_and_refresh_buffer(monkeypatch):
    _, pem = _generate_rsa_pem()
    settings = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key=pem,
        github_installation_id=42,
    )
    github_app_service._TOKEN_CACHE.clear()

    calls = 0
    expires_at = (datetime.now(UTC) + timedelta(minutes=30)).isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.method == "POST"
        assert request.url.path == "/app/installations/42/access_tokens"
        return httpx.Response(201, json={"token": f"ghs_tok_{calls}", "expires_at": expires_at})

    mock_transport = httpx.MockTransport(handler)
    orig_client = github_app_service._client
    monkeypatch.setattr(
        github_app_service,
        "_client",
        lambda bearer, transport=None: orig_client(bearer, transport=mock_transport),
    )

    assert installation_token(settings) == "ghs_tok_1"
    assert installation_token(settings) == "ghs_tok_1"
    assert calls == 1

    # Simulate token within the 120s refresh buffer
    github_app_service._TOKEN_CACHE[("6060157", 42)] = (
        "ghs_tok_1",
        datetime.now(UTC).timestamp() + 60,
    )
    assert installation_token(settings) == "ghs_tok_2"
    assert calls == 2
    github_app_service._TOKEN_CACHE.clear()


def test_list_org_repositories_pagination():
    _, pem = _generate_rsa_pem()
    settings = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key=pem,
        github_installation_id=77,
    )

    page1 = [
        {
            "id": i,
            "full_name": f"bizacuity/repo-{i}",
            "name": f"repo-{i}",
            "owner": {"login": "bizacuity"},
            "html_url": f"https://github.com/bizacuity/repo-{i}",
            "private": True,
            "default_branch": "main",
        }
        for i in range(1, 101)
    ]
    page2 = [
        {
            "id": 101,
            "full_name": "bizacuity/repo-101",
            "name": "repo-101",
            "owner": {"login": "bizacuity"},
            "html_url": "https://github.com/bizacuity/repo-101",
            "private": False,
            "default_branch": "develop",
        },
        {
            "id": 102,
            "full_name": "bizacuity/repo-102",
            "name": "repo-102",
            "owner": {"login": "bizacuity"},
            "html_url": "https://github.com/bizacuity/repo-102",
            "private": True,
            "default_branch": "main",
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/app/installations/77/access_tokens":
            return httpx.Response(
                201,
                json={
                    "token": "ghs_install_tok",
                    "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                },
            )
        if request.url.path == "/installation/repositories":
            assert request.headers["Authorization"] == "Bearer ghs_install_tok"
            page = request.url.params.get("page")
            return httpx.Response(200, json={"repositories": page1 if page == "1" else page2})
        return httpx.Response(404)

    repos = list_org_repositories(settings, transport=httpx.MockTransport(handler))
    assert len(repos) == 102
    assert repos[0] == {
        "id": 1,
        "fullName": "bizacuity/repo-1",
        "name": "repo-1",
        "owner": "bizacuity",
        "url": "https://github.com/bizacuity/repo-1",
        "private": True,
        "defaultBranch": "main",
        "installationId": 77,
    }
    assert repos[-1]["fullName"] == "bizacuity/repo-102"
    assert repos[-1]["installationId"] == 77


def test_resolve_github_token_app_vs_pat():
    _, pem = _generate_rsa_pem()
    app_settings = Settings(
        demo_password="synthetic-password-123",
        github_app_id="6060157",
        github_private_key=pem,
        github_installation_id=55,
        github_token="ghp_fallback",
    )
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            201,
            json={
                "token": "ghs_app_token",
                "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            },
        )
    )
    assert resolve_github_token(app_settings, transport=transport) == "ghs_app_token"

    pat_settings = Settings(
        demo_password="synthetic-password-123",
        github_token="ghp_fallback",
    )
    assert app_configured(pat_settings) is False
    assert resolve_github_token(pat_settings) == "ghp_fallback"
