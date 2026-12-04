from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import SEED, authenticate


def test_local_password_reset_is_single_use_and_revokes_sessions(tmp_path):
    settings = Settings(
        demo_password="synthetic-password-123", seed_file=SEED, runtime_file=tmp_path / "state.json"
    )
    with TestClient(create_app(settings)) as http:
        headers = authenticate(http, "mira@example.test")
        unknown = http.post(
            "/api/v1/auth/password-reset/request",
            headers=headers,
            json={"email": "nobody@example.test"},
        )
        assert unknown.status_code == 200
        assert unknown.json()["demoToken"] is None
        first = http.post(
            "/api/v1/auth/password-reset/request",
            headers=headers,
            json={"email": "mira@example.test"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["delivery"] == "LOCAL_ONLY"
        second = http.post(
            "/api/v1/auth/password-reset/request",
            headers=headers,
            json={"email": "mira@example.test"},
        )
        assert second.status_code == 200, second.text
        assert (
            http.post(
                "/api/v1/auth/password-reset/complete",
                headers=headers,
                json={"token": first.json()["demoToken"], "password": "new-synthetic-password-123"},
            ).status_code
            == 404
        )
        completed = http.post(
            "/api/v1/auth/password-reset/complete",
            headers=headers,
            json={"token": second.json()["demoToken"], "password": "new-synthetic-password-123"},
        )
        assert completed.status_code == 200, completed.text
        assert completed.json()["sessionsRevoked"] is True
        assert http.get("/api/v1/me").status_code == 401
        http.cookies.clear()
        assert (
            http.post(
                "/api/v1/auth/password-reset/complete",
                json={
                    "token": second.json()["demoToken"],
                    "password": "another-synthetic-password-123",
                },
            ).status_code
            == 404
        )
        assert (
            http.post(
                "/api/v1/auth/login",
                json={"email": "mira@example.test", "password": "synthetic-password-123"},
            ).status_code
            == 401
        )
        assert (
            http.post(
                "/api/v1/auth/login",
                json={"email": "mira@example.test", "password": "new-synthetic-password-123"},
            ).status_code
            == 200
        )
