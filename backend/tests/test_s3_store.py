import hashlib
import io
import json
import threading
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import actor_from_session, login
from app.store_s3 import S3JsonStore

SEED = Path(__file__).resolve().parents[1] / "data/seed/acuityflow_demo_8_users.json"


def s3_error(code):
    return ClientError({"Error": {"Code": code, "Message": code}}, "PutObject")


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.lock = threading.Lock()

    def get_object(self, *, Bucket, Key):
        with self.lock:
            data = self.objects.get((Bucket, Key))
            if data is None:
                raise s3_error("NoSuchKey")
            return {"Body": io.BytesIO(data), "ETag": hashlib.md5(data).hexdigest()}

    def put_object(self, *, Bucket, Key, Body, ContentType, IfNoneMatch=None, IfMatch=None):
        assert ContentType == "application/json"
        with self.lock:
            old = self.objects.get((Bucket, Key))
            if IfNoneMatch == "*" and old is not None:
                raise s3_error("PreconditionFailed")
            if IfMatch is not None and (old is None or hashlib.md5(old).hexdigest() != IfMatch):
                raise s3_error("PreconditionFailed")
            self.objects[(Bucket, Key)] = Body


def make_store(client):
    return S3JsonStore(
        SEED,
        "test-bucket",
        "acuityflow/state.json",
        "ap-south-2",
        "synthetic-password-123",
        client=client,
    )


def test_login_is_visible_to_another_instance():
    s3 = FakeS3()
    first = make_store(s3)
    second = make_store(s3)
    signing_secret = "test-only-session-signing-secret-32-characters"
    session, _, principal = login(
        first, "admin@example.test", "synthetic-password-123", 60, signing_secret
    )

    assert actor_from_session(second, session, signing_secret) == principal
    assert len(second.snapshot()["tables"]["auth_sessions"]) == 0
    assert json.loads(s3.objects[("test-bucket", "acuityflow/state.json")])["tables"]


def test_protected_routes_share_session_between_app_instances(monkeypatch):
    import boto3

    s3 = FakeS3()
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: s3)
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        s3_state_bucket="test-bucket",
        s3_profile="",
    )
    with TestClient(create_app(settings)) as first:
        response = first.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.test", "password": "synthetic-password-123"},
        )
        assert response.status_code == 200, response.text
        session_cookie = first.cookies["af_session"]

    with TestClient(create_app(settings)) as second:
        second.cookies.set("af_session", session_cookie)
        assert second.get("/api/v1/projects").status_code == 200
        assert second.get("/api/v1/work-calendars").status_code == 200
        assert second.get("/api/v1/integrations").status_code == 200


def test_suite_uses_local_json_even_with_local_s3_env():
    assert Settings().s3_state_bucket == ""


def test_environment_credentials_override_unavailable_local_profile(monkeypatch):
    import boto3

    s3 = FakeS3()
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-access-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret-key")
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: s3)

    def fail_session(*args, **kwargs):
        raise AssertionError("Local AWS profile must not be used with environment credentials")

    monkeypatch.setattr(boto3, "Session", fail_session)
    store = S3JsonStore(
        SEED,
        "test-bucket",
        "acuityflow/state.json",
        "ap-southeast-2",
        "synthetic-password-123",
        profile="OfficeLaptopAcuityFlow",
    )

    assert store.snapshot()["tables"]["users"]


def test_concurrent_json_update_fails_without_overwriting():
    s3 = FakeS3()
    first = make_store(s3)
    second = make_store(s3)

    with pytest.raises(HTTPException) as error, first.transaction() as first_rows:
        first_rows["auth_sessions"].clear()
        with second.transaction() as second_rows:
            second_rows["notifications"].clear()

    assert error.value.status_code == 409
    assert first.snapshot() == second.snapshot()
