"""GitHub polling uses synthetic responses and, optionally, isolated PostgreSQL."""

import gzip
import os
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.job_queue import JobQueue, PermanentJobError, RetryableJobError
from app.relational_github_poll import (
    CURSOR_OVERLAP,
    PAGE_TASK,
    _download_page,
    _issues,
    _poll_repository,
    _start,
    poll_github_page,
    schedule_github_polls,
)

REPOSITORY = {"full_name": "example/demo", "external_id": "220"}
ISSUE_TIME = "2026-11-14T20:00:00Z"
REPOSITORY_PATH = "/repos/example/demo"


def issue(number, *, title="Issue", **extra):
    return {
        "id": number + 1000,
        "number": number,
        "repository_url": "https://api.github.com/repos/example/demo",
        "title": title,
        "body": None,
        "state": "open",
        "updated_at": ISSUE_TIME,
        **extra,
    }


def fake_client(pages, requests):
    def respond(request):
        assert request.url.host == "api.github.com"
        requests.append(request)
        if request.url.path == REPOSITORY_PATH:
            return httpx.Response(200, json={"id": 220, "full_name": "example/demo"})
        assert request.url.path == REPOSITORY_PATH + "/issues"
        assert request.url.params["state"] == "all"
        page = int(request.url.params["page"])
        result = pages[page]
        headers = (
            {"Link": '<https://elsewhere.example/issues?page=2>; rel="next"'}
            if page + 1 in pages
            else {}
        )
        return httpx.Response(200, json=result, headers=headers)

    return httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(respond))


class Storage:
    def __init__(self):
        self.files = {}
        self.fail_once = False

    def archive_json(self, key, content):
        if self.fail_once:
            self.fail_once = False
            raise HTTPException(503, "Fixture storage error")
        raw = gzip.compress(content)
        self.files[key] = raw
        return {
            "bucket": "fixture",
            "key": key,
            "sha256": sha256(raw).hexdigest(),
            "size_bytes": len(raw),
            "version_id": "fixture",
        }

    def read(self, reference):
        value = self.files[reference["key"]]
        assert sha256(value).hexdigest() == reference["sha256"]
        return value


def test_pagination_uses_fixed_origin_and_filters_pull_requests():
    requests = []
    with fake_client(
        {1: [issue(10), issue(20, pull_request={"url": "irrelevant"})], 2: []}, requests
    ) as api:
        raw, has_next = _download_page(
            api, REPOSITORY, {"page": 1, "since": "2026-11-14T19:00:00.500000+00:00"}
        )
    assert has_next
    assert [value.number for value in _issues(raw, REPOSITORY)] == [10]
    assert requests[1].url.params["since"] == "2026-11-14T19:00:00Z"


@pytest.mark.parametrize(
    ("status", "headers", "error", "detail"),
    [
        (401, {}, PermanentJobError, "GITHUB_POLL_CREDENTIAL_REJECTED"),
        (403, {"X-RateLimit-Remaining": "0", "Retry-After": "90"}, RetryableJobError, 90),
        (429, {}, RetryableJobError, 60),
        (503, {}, RetryableJobError, None),
    ],
)
def test_http_failure_is_classified_without_logging_body(status, headers, error, detail):
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(status, headers=headers, text="private provider error")
    )
    with httpx.Client(base_url="https://api.github.com", transport=transport) as api:
        with pytest.raises(error) as caught:
            _download_page(api, REPOSITORY, {"page": 1, "since": None})
    if error is RetryableJobError:
        assert caught.value.retry_after_seconds == detail
    else:
        assert str(caught.value) == detail


def test_secondary_limit_without_headers_retries():
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(403, json={"message": "Secondary rate limit"})
    )
    with httpx.Client(base_url="https://api.github.com", transport=transport) as api:
        with pytest.raises(RetryableJobError) as caught:
            _download_page(api, REPOSITORY, {"page": 1, "since": None})
    assert caught.value.retry_after_seconds == 60


def test_repository_identity_mismatch_blocks_issue_lookup():
    requests = []

    def wrong_repository(request):
        requests.append(request)
        return httpx.Response(200, json={"id": 221, "full_name": "example/demo"})

    with httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(wrong_repository)
    ) as api:
        with pytest.raises(PermanentJobError, match="GITHUB_POLL_REPOSITORY_CHANGED"):
            _download_page(api, REPOSITORY, {"page": 1, "since": None})
    assert len(requests) == 1


@pytest.fixture
def polling_database():
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")
    worker_dsn = os.getenv("ACUITY_TEST_GITHUB_WORKER_DATABASE_URL", dsn)
    with ConnectionPool(dsn, open=False) as pool, ConnectionPool(worker_dsn, open=False) as worker:
        with pool.connection() as conn:
            # This fixture uses a fixed provider ID; clear its canonical cache so
            # repeated runs cannot inherit a newer issue from a previous test.
            conn.execute("DELETE FROM integration.github_comments WHERE item_id IN (SELECT id FROM integration.github_items WHERE repository_id=220)")
            conn.execute("DELETE FROM integration.github_reviews WHERE item_id IN (SELECT id FROM integration.github_items WHERE repository_id=220)")
            conn.execute("DELETE FROM integration.github_items WHERE repository_id=220")
            conn.execute("DELETE FROM integration.github_repositories WHERE github_id=220")
            connection_id, project_id, repo_row_id = uuid4(), uuid4(), uuid4()
            employee_id, department_id = uuid4(), uuid4()
            key = str(connection_id)
            conn.execute(
                "INSERT INTO people.users (id, employee_no, display_name, status)"
                " VALUES (%s, %s, 'Fixture actor', 'active')",
                (employee_id, key),
            )
            conn.execute(
                "INSERT INTO people.org_units (id, code, name, kind, status)"
                " VALUES (%s, %s, 'Fixture department', 'department', 'active')",
                (department_id, key),
            )
            conn.execute(
                """
                INSERT INTO people.projects (id, department_id, code, name, status, timezone)
                VALUES (%s, %s, %s, 'Fixture project', 'active', 'UTC')
                """,
                (project_id, department_id, key),
            )
            conn.execute(
                """
                INSERT INTO integration.connections (id, provider, account_key, secret_ref, state, sync_config)
                VALUES (%s, 'github', %s, 'GITHUB_TOKEN', 'active', %s)
                """,
                (connection_id, key, Jsonb({"creator_id": str(employee_id), "poll_enabled": True})),
            )
            conn.execute(
                """
                INSERT INTO integration.external_records
                    (id, connection_id, kind, external_id, project_id, title, state, synced_at)
                VALUES (%s, %s, 'repository', '220', %s, 'example/demo', 'active', now())
                """,
                (repo_row_id, connection_id, project_id),
            )
            conn.execute(
                """
                INSERT INTO integration.external_links (kind, source_id, project_id)
                VALUES ('project_repository', %s, %s)
                """,
                (repo_row_id, project_id),
            )
        yield pool, JobQueue(worker), connection_id
        with pool.connection() as conn:
            conn.execute("DELETE FROM ops.jobs WHERE connection_id=%s", (connection_id,))
            conn.execute(
                "DELETE FROM integration.external_links WHERE source_id=%s", (repo_row_id,)
            )
            conn.execute(
                "DELETE FROM integration.external_records WHERE connection_id=%s", (connection_id,)
            )
            conn.execute("DELETE FROM integration.connections WHERE id=%s", (connection_id,))
            conn.execute("DELETE FROM work.work_items WHERE project_id=%s", (project_id,))
            conn.execute("DELETE FROM integration.github_comments WHERE item_id IN (SELECT id FROM integration.github_items WHERE repository_id=220)")
            conn.execute("DELETE FROM integration.github_reviews WHERE item_id IN (SELECT id FROM integration.github_items WHERE repository_id=220)")
            conn.execute("DELETE FROM integration.github_items WHERE repository_id=220")
            conn.execute("DELETE FROM integration.github_repositories WHERE github_id=220")
            conn.execute("DELETE FROM people.projects WHERE id=%s", (project_id,))
            conn.execute("DELETE FROM people.org_units WHERE id=%s", (department_id,))
            conn.execute("DELETE FROM people.users WHERE id=%s", (employee_id,))


def read_state(pool, connection_id):
    with pool.connection() as conn:
        watermark = conn.execute(
            "SELECT issues_polled_through FROM integration.connections WHERE id=%s",
            (connection_id,),
        ).fetchone()[0]
        issues = conn.execute(
            """
            SELECT r.external_id,g.title,r.raw_payload_key
            FROM integration.external_records r
            JOIN work.work_items w ON w.id=r.item_id
            JOIN integration.github_items g ON g.id=w.github_item_id
            WHERE r.connection_id=%s AND r.kind='issue' ORDER BY r.external_id
            """,
            (connection_id,),
        ).fetchall()
    return watermark, issues


def test_full_then_incremental_poll_archives_pages_and_advances_completed_watermark(
    polling_database,
    monkeypatch,
):
    pool, queue, connection_id = polling_database
    storage = Storage()
    requests = []
    start = datetime.now(UTC)
    schedule_github_polls(queue.pool)
    schedule_github_polls(queue.pool)
    with pool.connection() as conn:
        found = _start(conn, _poll_repository(conn, connection_id))
    assert not found["queued"]
    job = queue.claim(("scheduled",))
    assert job.payload["task"] == PAGE_TASK
    assert job.id == found["job_id"]
    assert job.payload["since"] is None
    full = {1: [issue(10, title="Open")], 2: [issue(20, title="Closed", state="closed")]}
    with fake_client(full, requests) as api:
        storage.fail_once = True
        with pytest.raises(HTTPException):
            poll_github_page(queue.pool, storage, job, "mock-token", client=api)
        assert read_state(pool, connection_id) == (None, [])
        with pytest.raises(RetryableJobError):
            poll_github_page(
                queue.pool, storage, replace(job, lease_token=uuid4()), "mock-token", client=api
            )
        assert read_state(pool, connection_id) == (None, [])

        def interrupt_after_archive(*args):
            raise RetryableJobError()

        with monkeypatch.context() as patch:
            patch.setattr("app.relational_github_poll.apply_github_issue", interrupt_after_archive)
            with pytest.raises(RetryableJobError):
                poll_github_page(queue.pool, storage, job, "mock-token", client=api)
        assert read_state(pool, connection_id) == (None, [])
        with pool.connection() as conn:
            checkpoint = conn.execute(
                "SELECT payload FROM ops.jobs WHERE id=%s", (job.id,)
            ).fetchone()[0]
        assert checkpoint["raw_object"]["key"] in storage.files

        request_count = len(requests)
        poll_github_page(
            queue.pool, storage, replace(job, payload=checkpoint), "mock-token", client=api
        )
        assert len(requests) == request_count
        assert queue.succeed(job)
        watermark, issues = read_state(pool, connection_id)
        assert watermark is None and [record[:2] for record in issues] == [("1010", "Open")]
        page_two = queue.claim(("scheduled",))
        assert page_two.payload["page"] == 2
        poll_github_page(queue.pool, storage, page_two, "mock-token", client=api)
        assert queue.succeed(page_two)

    watermark, issues = read_state(pool, connection_id)
    assert abs((watermark - start).total_seconds()) < 5
    assert [record[:2] for record in issues] == [("1010", "Open"), ("1020", "Closed")]
    assert all(record[2] in storage.files for record in issues)
    with pool.connection() as conn:
        incremental = _start(conn, _poll_repository(conn, connection_id))
    assert incremental["queued"]
    next_run = queue.claim(("scheduled",))
    assert datetime.fromisoformat(next_run.payload["since"]) == watermark - CURSOR_OVERLAP
    newer = {1: [issue(10, title="Edited", updated_at="2026-11-16T20:00:00Z")]}
    with fake_client(newer, requests) as api:
        poll_github_page(queue.pool, storage, next_run, "mock-token", client=api)
    assert queue.succeed(next_run)
    assert read_state(pool, connection_id)[1][0][:2] == ("1010", "Edited")
    schedule_github_polls(queue.pool)
    assert queue.claim(("scheduled",)) is None


def test_disabled_poll_exits_before_http(polling_database):
    pool, queue, connection_id = polling_database
    with pool.connection() as conn:
        _start(conn, _poll_repository(conn, connection_id))
        conn.execute(
            """
            UPDATE integration.connections
            SET sync_config = sync_config || '{"poll_enabled": false}'::jsonb WHERE id=%s
            """,
            (connection_id,),
        )
    requests = []
    claimed = queue.claim(("scheduled",))
    with fake_client({1: []}, requests) as api:
        with pytest.raises(PermanentJobError, match="GITHUB_POLL_DISABLED"):
            poll_github_page(queue.pool, Storage(), claimed, "mock-token", client=api)
    assert requests == []
