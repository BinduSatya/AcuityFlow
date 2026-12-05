from fastapi.testclient import TestClient

from app.config import Settings
from app.mail import MailDeliveryError
from app.main import create_app
from tests.test_core import SEED


def configured_client(tmp_path):
    return TestClient(
        create_app(
            Settings(
                demo_password="synthetic-password-123",
                seed_file=SEED,
                runtime_file=tmp_path / "state.json",
                google_app_password="fake app password",
            )
        )
    )


def test_signup_retries_after_mail_failure_and_keeps_token_out_of_response(tmp_path, monkeypatch):
    sent = []

    def send(settings, **message):
        if not sent:
            sent.append(None)
            raise MailDeliveryError("test failure")
        sent.append(message)

    monkeypatch.setattr("app.identity_mail.send_mail", send)
    email = "newadmin@example.test"
    payload = {"name": "New Admin", "email": email, "organisation_name": "New Organisation"}
    with configured_client(tmp_path) as http:
        assert http.post("/api/v1/auth/signup", json=payload).status_code == 503
        result = http.post("/api/v1/auth/signup", json=payload)
        assert result.status_code == 201, result.text
        assert result.json()["verification"]["delivery"] == "EMAIL_SENT"
        assert result.json()["verification"]["demoToken"] is None
        assert sent[1]["recipient"] == email
        token = sent[1]["text_body"].split("One-time token: ", 1)[1].splitlines()[0]
        assert (
            http.post(
                "/api/v1/auth/verify-email",
                json={"email": email, "token": token, "password": "synthetic-password-123"},
            ).status_code
            == 200
        )


def test_public_reset_hides_account_existence_and_only_delivers_to_known_account(
    tmp_path, monkeypatch
):
    sent = []
    monkeypatch.setattr("app.identity_mail.send_mail", lambda _, **mail: sent.append(mail))
    with configured_client(tmp_path) as http:
        known = http.post(
            "/api/v1/auth/password-reset/request", json={"email": "MIRA@example.test"}
        )
        unknown = http.post(
            "/api/v1/auth/password-reset/request", json={"email": "nobody@example.test"}
        )
        assert known.status_code == unknown.status_code == 200
        assert (
            known.json()
            == unknown.json()
            == {
                "status": "REQUEST_ACCEPTED",
                "delivery": "EMAIL_REQUEST_ACCEPTED",
                "demoToken": None,
            }
        )
        assert len(sent) == 1
        assert sent[0]["recipient"] == "mira@example.test"
        token = sent[0]["text_body"].split("One-time token: ", 1)[1].splitlines()[0]
        assert (
            http.post(
                "/api/v1/auth/password-reset/complete",
                json={"token": token, "password": "replacement-synthetic-password"},
            ).status_code
            == 200
        )
