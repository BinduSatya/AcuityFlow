import base64
import gzip
import hashlib
import hmac
import io
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import boto3
import httpx
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import job_queue
from app.attachments_service import form_context
from app.config import Settings
from app.github_service import (
    connect_repository,
    ingest_webhook,
    process_queued_webhook,
    sync_repository,
)
from app.main import create_app
from app.object_storage import S3Storage
from app.retention_service import run_retention
from tests.test_attachments import png_bytes
from tests.test_core import SEED, authenticate


class MemoryS3Client:
    def __init__(self):
        self.objects = {}
        self.fail_put = False
        self.reads = []

    def put_object(self, **params):
        key = params["Key"]
        if self.fail_put:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
        if key in self.objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.objects[key] = params
        return {"VersionId": "saved-version"}

    def head_object(self, **params):
        obj = self.objects[params["Key"]]
        return {
            "VersionId": "saved-version",
            "ContentLength": len(obj["Body"]),
            "Metadata": obj["Metadata"],
        }

    def get_object(self, **params):
        assert params["VersionId"] == "saved-version"
        self.reads.append(params["Key"])
        return {"Body": io.BytesIO(self.objects[params["Key"]]["Body"])}

    def delete_object(self, **params):
        assert params["VersionId"] == "saved-version"
        self.objects.pop(params["Key"], None)
        return {}


def test_s3_exact_put_checksum_and_conditional_retry():
    client = boto3.client(
        "s3", region_name="ap-south-1", aws_access_key_id="testing", aws_secret_access_key="testing"
    )
    stubber = Stubber(client)
    data = b"report bytes"
    digest = hashlib.sha256(data)
    key = "reports/example/1.pdf"
    params = {
        "Bucket": "private-test",
        "Key": key,
        "Body": data,
        "ContentType": "application/pdf",
        "CacheControl": "private, no-store",
        "IfNoneMatch": "*",
        "ChecksumSHA256": base64.b64encode(digest.digest()).decode(),
        "Metadata": {"sha256": digest.hexdigest()},
        "ServerSideEncryption": "aws:kms",
        "SSEKMSKeyId": "test-key",
    }
    stubber.add_client_error(
        "put_object", service_error_code="PreconditionFailed", expected_params=params
    )
    stubber.add_response(
        "head_object",
        {
            "VersionId": "first-version",
            "Metadata": params["Metadata"],
            "ContentLength": len(data),
        },
        {"Bucket": "private-test", "Key": key},
    )
    with stubber:
        assert S3Storage(client, "private-test", "test-key").put(key, data, "application/pdf") == {
            "bucket": "private-test",
            "key": key,
            "version_id": "first-version",
            "sha256": digest.hexdigest(),
            "size_bytes": len(data),
        }
    stubber.assert_no_pending_responses()


def test_private_s3_files_auth_integrity_and_retention(tmp_path, monkeypatch):
    client = MemoryS3Client()
    s3 = S3Storage(client, "private-test")
    monkeypatch.setattr("app.main.build_s3_storage", lambda config: s3)
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
        exports_dir=tmp_path / "exports",
        attachments_dir=tmp_path / "files",
    )
    with TestClient(create_app(settings)) as http:
        store = http.app.state.store
        headers = authenticate(http, "mira@example.test")
        image = png_bytes()
        form_url = "/api/v1/review-forms/as-nov-m2-self/attachments"
        uploaded = http.post(
            form_url, headers={**headers, "content-type": "image/png"}, content=image
        )
        assert uploaded.status_code == 201, uploaded.text
        assert "raw_object" not in uploaded.json() and "object" not in uploaded.json()
        attachment_id = uploaded.json()["id"]
        attachment_key = f"files/{attachment_id}/{attachment_id}.png"
        attachment_url = f"/api/v1/attachments/{attachment_id}/download"
        assert http.get(attachment_url).content == image
        assert not settings.attachments_dir.exists()

        def closes_during_upload(tables, actor, form_id):
            if len(client.objects) > 1:
                raise HTTPException(409, "Review form closed during upload")
            return form_context(tables, actor, form_id)

        with monkeypatch.context() as race:
            race.setattr("app.attachments_service.form_context", closes_during_upload)
            assert (
                http.post(
                    form_url, headers={**headers, "content-type": "image/png"}, content=image
                ).status_code
                == 409
            )
        assert list(client.objects) == [attachment_key]

        client.fail_put = True
        assert (
            http.post(
                form_url, headers={**headers, "content-type": "image/png"}, content=image
            ).status_code
            == 503
        )
        client.fail_put = False
        created = http.post(
            "/api/v1/exports",
            headers=headers,
            json={"result_id": "result-oct", "format": "pdf"},
        )
        assert created.status_code == 201, created.text
        export_id = created.json()["id"]
        report_key = f"reports/{export_id}/1.pdf"
        report_url = f"/api/v1/exports/{export_id}"
        assert http.get(report_url).status_code == 200
        report = http.get(report_url + "/download")
        assert report.content.startswith(b"%PDF")
        assert report.headers["cache-control"] == "private, no-store"
        assert not settings.exports_dir.exists()

        authenticate(http, "leo@example.test")
        assert http.get(report_url + "/download").status_code == 404
        assert http.get(attachment_url).status_code == 404
        assert client.reads == [attachment_key, report_key]

        authenticate(http, "mira@example.test")
        client.objects[attachment_key]["Body"] = b"corrupted"
        assert http.get(attachment_url).status_code == 503
        stamp = datetime.now(UTC) + timedelta(hours=2)
        counts = run_retention(store, stamp, settings.exports_dir, object_storage=s3)
        assert counts["exports"] == counts["filesDeleted"] == 1
        assert report_key not in client.objects and attachment_key in client.objects
        assert http.get(report_url).status_code == 410
        assert not run_retention(store, stamp, settings.exports_dir, object_storage=s3)[
            "filesDeleted"
        ]


def test_signed_webhook_uses_archived_bytes_and_durable_dedupe(tmp_path, monkeypatch):
    client = MemoryS3Client()
    storage = S3Storage(client, "private-test")
    settings = Settings(
        demo_password="synthetic-password-123",
        seed_file=SEED,
        runtime_file=tmp_path / "state.json",
    )
    issue = {
        "id": 131,
        "number": 13,
        "title": "Queued issue",
        "state": "open",
        "updated_at": "2026-12-05T15:00:00Z",
    }
    batch = b"[" + json.dumps(issue).encode() + b"]\n"

    def upstream(request):
        if request.url.path.endswith("/issues"):
            return httpx.Response(200, content=batch)
        return httpx.Response(
            200,
            json={
                "id": 99,
                "full_name": "acme/service",
                "html_url": "https://example.test/service",
            },
        )

    queue_messages = {}

    class Queue:
        def __init__(self, pool):
            assert pool is fake_pool

        def enqueue(self, *, kind, dedupe_key, payload):
            assert kind == "webhook"
            assert payload["raw_object"]["key"] in client.objects
            inserted = dedupe_key not in queue_messages
            queue_messages.setdefault(dedupe_key, payload)
            return SimpleNamespace(inserted=inserted)

    fake_pool = object()
    monkeypatch.setattr(job_queue, "JobQueue", Queue)
    transport = httpx.MockTransport(upstream)
    with (
        TestClient(create_app(settings)) as http,
        httpx.Client(base_url="https://example.test", transport=transport) as provider,
    ):
        authenticate(http)
        actor = http.get("/api/v1/me").json()
        store = http.app.state.store
        store.pool = fake_pool
        connection_id = connect_repository(
            store, actor, "proj-gh", "acme", "service", "test-token", provider
        )["connectionId"]
        sync_repository(store, actor, connection_id, "test-token", provider, object_storage=storage)
        manifest = store.snapshot()["tables"]["provider_raw_runs"][0]["pages"]
        page = manifest[0]["key"]
        assert page.endswith("/1.json.gz")
        assert gzip.decompress(client.objects[page]["Body"]) == batch

        payload = {"repository": {"id": 99}, "issue": {**issue, "id": 132}}
        raw = json.dumps(payload, indent=2).encode()
        valid = "sha256=" + hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()

        def accept(signature):
            return ingest_webhook(
                store,
                connection_id,
                "test-secret",
                "delivery",
                signature,
                "issues",
                raw,
                payload,
                object_storage=storage,
            )

        with pytest.raises(HTTPException) as exc:
            accept("invalid")
        assert exc.value.status_code == 401
        assert not queue_messages and len(client.objects) == 1
        client.fail_put = True
        with pytest.raises(HTTPException) as exc:
            accept(valid)
        assert exc.value.status_code == 503
        assert not queue_messages
        client.fail_put = False
        assert accept(valid) == {"status": "ACCEPTED"}
        assert accept(valid) == {"status": "DUPLICATE"}
        job = next(iter(queue_messages.values()))
        assert "issue" not in job
        raw_key = f"raw/github/{connection_id}/2026-12-05/delivery.json.gz"
        assert gzip.decompress(client.objects[raw_key]["Body"]) == raw
        assert process_queued_webhook(store, storage, job) == {"status": "CREATED"}
        assert process_queued_webhook(store, storage, job) == {"status": "DUPLICATE"}
        assert accept(valid) == {"status": "DUPLICATE"}
        assert len(store.snapshot()["tables"]["webhook_inbox"]) == 1
