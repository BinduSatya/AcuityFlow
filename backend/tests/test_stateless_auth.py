"""Both login methods use signed, self-contained browser credentials."""

import base64
import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.session_token import read_session
from tests.test_core import SEED, authenticate


@pytest.fixture
def auth_client(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client, settings


def _decode_body(session):
    body = session.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def test_password_login_issues_claims_without_session_row(auth_client):
    http, settings = auth_client
    authenticate(http)
    session = http.cookies["af_session"]
    claims = read_session(session, settings.session_signing_secret)
    assert claims["email"] == "admin@example.test"
    assert claims["role"] == "ADMIN"
    assert claims["userId"] == http.get("/api/v1/me").json()["userId"]
    assert http.app.state.store.snapshot()["tables"]["auth_sessions"] == []


def test_changing_role_inside_cookie_cannot_grant_access(auth_client):
    http, _ = auth_client
    authenticate(http, "mira@example.test")
    parts = http.cookies["af_session"].split(".")
    claims = _decode_body(http.cookies["af_session"])
    claims["role"] = "ADMIN"
    parts[1] = (
        base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode())
        .rstrip(b"=")
        .decode()
    )
    http.cookies.set("af_session", ".".join(parts))
    assert http.get("/api/v1/me").status_code == 401


def test_role_change_and_logout_invalidate_existing_cookie(auth_client):
    http, _ = auth_client
    authenticate(http)
    old_session = http.cookies["af_session"]
    with http.app.state.store.transaction() as tables:
        next(row for row in tables["memberships"] if row["id"] == "mem-admin")["role"] = (
            "CONTRIBUTOR"
        )
    assert http.get("/api/v1/me").status_code == 401
    with http.app.state.store.transaction() as tables:
        next(row for row in tables["memberships"] if row["id"] == "mem-admin")["role"] = "ADMIN"
    assert http.get("/api/v1/me").status_code == 200
    csrf = {"x-csrf-token": http.cookies["af_csrf"]}
    assert http.post("/api/v1/auth/logout", headers=csrf).status_code == 204
    http.cookies.set("af_session", old_session)
    assert http.get("/api/v1/me").status_code == 401


def test_write_requires_csrf_bound_to_signed_cookie(auth_client):
    http, _ = auth_client
    authenticate(http)
    assert http.post("/api/v1/jobs/run-due", headers={"x-csrf-token": "forged"}).status_code == 403
    assert (
        http.post(
            "/api/v1/jobs/run-due", headers={"x-csrf-token": http.cookies["af_csrf"]}
        ).status_code
        != 403
    )
