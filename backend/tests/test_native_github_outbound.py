"""GitHub writes are verified against a fake provider and a disposable native database."""

import json
import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest

from app.job_queue import PermanentJobError, RetryableJobError
from app.relational_github import GitHubIssue
from app.relational_github_outbound import (
    _matches_create,
    _plan_patch,
    _with_marker,
    remove_sync_marker,
)


def test_creation_marker_requires_verified_author_and_exact_intent():
    job_id = uuid4()
    intent = {
        "marker_token": "a" * 32,
        "create_author_id": 17,
        "desired": {"title": "A work item", "description": "Private test", "state": "open"},
    }
    body = _with_marker("Private test", (job_id, intent["marker_token"]))
    issue = GitHubIssue(
        id=12,
        number=12,
        title="A work item",
        body=body,
        state="open",
        updated_at=datetime.now(UTC),
        user={"id": 17},
    )
    assert issue.fields()["description"] == "Private test"
    assert remove_sync_marker(body + "\nOther content") == body + "\nOther content"
    assert _matches_create(issue, job_id, intent)
    assert not _matches_create(issue.model_copy(update={"user": None}), job_id, intent)
    assert not _matches_create(issue.model_copy(update={"title": "Copied"}), job_id, intent)
    assert not _matches_create(issue, job_id, {**intent, "create_author_id": 18})


def test_patch_is_minimal_and_reports_only_conflicting_fields():
    original = {"title": "Original", "description": "Body", "state": "open"}
    desired = {**original, "title": "Local", "state": "closed"}
    remote = {**original, "description": "Remote body", "title": "Remote title"}
    patch, conflicts = _plan_patch(desired, original, remote)
    assert patch == {"title": "Local", "state": "closed"}
    assert conflicts == ["title"]
    assert _plan_patch(desired, original, desired) == ({}, [])


class FakeArchive:
    def __init__(self):
        self.objects = {}

    def archive_json(self, key, data):
        self.objects[key] = data
        return {
            "bucket": "test-bucket",
            "key": key,
            "version_id": "test-version",
            "sha256": sha256(data).hexdigest(),
            "size_bytes": len(data),
        }


def test_durable_create_update_conflict_and_permission_recheck(monkeypatch):
    dsn = os.getenv("ACUITY_TEST_GITHUB_OUTBOUND_DATABASE_URL")
    if not dsn:
        pytest.skip("Requires an isolated migrated PostgreSQL 16 database")
    import psycopg
    from psycopg_pool import ConnectionPool

    from app import relational_github_outbound as outbound
    from app.job_queue import JobQueue
    from app.relational_identity import NativeActor

    tag = uuid4().hex[:12]
    repo_number = uuid4().int % (2**60) + 1
    with psycopg.connect(dsn) as conn:

        def insert(statement, args=()):
            return conn.execute(f"{statement} RETURNING id", args).fetchone()[0]

        admin_id = insert(
            """INSERT INTO people.users (employee_no,display_name,status,email)
               VALUES (%s,'Verification Admin','active',%s)""",
            (tag, f"{tag}@example.test"),
        )
        conn.execute(
            """INSERT INTO people.user_roles(user_id,role_id)
            SELECT %s,id FROM people.roles WHERE code='ADMIN'""",
            (admin_id,),
        )
        department = insert(
            "INSERT INTO people.org_units (kind,code,name,status) VALUES ('department',%s,'Test','active')",
            (tag,),
        )
        project = insert(
            """INSERT INTO people.projects (department_id,code,name,status,timezone)
               VALUES (%s,%s,'Test project','active','UTC')""",
            (department, tag),
        )
        connection = insert(
            """INSERT INTO integration.connections(provider,account_key,secret_ref,state,sync_config)
               VALUES ('github',%s,'GITHUB_TOKEN','active',
                       jsonb_build_object('creator_id',%s::text,'write_enabled',true))""",
            (f"repository:{repo_number}", str(admin_id)),
        )
        repository = insert(
            """INSERT INTO integration.external_records(connection_id,kind,external_id,project_id,title,state,synced_at)
               VALUES (%s,'repository',%s,%s,'example/outbound','active',now())""",
            (connection, str(repo_number), project),
        )
        conn.execute(
            """INSERT INTO integration.external_links(kind,source_id,project_id)
                VALUES ('project_repository',%s,%s)""",
            (repository, project),
        )
        item = insert(
            """INSERT INTO work.work_items(project_id,kind,title,description,status,creator_id)
               VALUES (%s,'ticket','First title','Original body','open',%s)""",
            (project, admin_id),
        )

    def api_configure(conn):
        conn.execute("SET ROLE acuity_api")
        conn.commit()

    def worker_configure(conn):
        conn.execute("SET ROLE acuity_worker")
        conn.commit()

    actor = NativeActor(admin_id, f"{tag}@example.test", "Test", ("ADMIN",), ("work.write",))
    archive = FakeArchive()
    issue = None
    attempts = {"POST": 0, "PATCH": 0}
    inbox_time = datetime.now(UTC).replace(microsecond=0)
    issues_path = "/repos/example/outbound/issues"

    def github(request):
        nonlocal issue
        if request.url.path == f"/repositories/{repo_number}":
            return httpx.Response(200, json={"id": repo_number, "full_name": "example/outbound"})
        if request.url.path == "/user":
            return httpx.Response(200, json={"id": 777})
        if request.method == "POST" and request.url.path == issues_path:
            attempts["POST"] += 1
            sent = json.loads(request.content)
            issue = {
                **sent,
                "id": 55,
                "number": 18,
                "user": {"id": 777},
                "state": "open",
                "created_at": inbox_time.isoformat(),
                "updated_at": inbox_time.isoformat(),
            }
            raise httpx.ReadTimeout("Synthetic create accepted before timeout", request=request)
        if request.method == "GET" and request.url.path == issues_path:
            return httpx.Response(200, json=[{**issue, "id": 56, "user": {"id": 778}}, issue])
        if request.url.path == f"{issues_path}/18":
            if request.method == "GET":
                return httpx.Response(200, json=issue)
            attempts["PATCH"] += 1
            assert json.loads(request.content) == {"title": "Revised local title"}
            issue = {**issue, "title": "Revised local title"}
            raise httpx.ReadTimeout("Synthetic update accepted before timeout", request=request)
        pytest.fail(f"Unexpected mocked GitHub request: {request.method} {request.url.path}")

    monkeypatch.setattr(
        outbound,
        "_client",
        lambda _: httpx.Client(
            base_url="https://api.github.com", transport=httpx.MockTransport(github)
        ),
    )
    with (
        ConnectionPool(dsn, min_size=1, max_size=2, configure=api_configure) as api,
        ConnectionPool(dsn, min_size=1, max_size=3, configure=worker_configure) as worker,
    ):
        queue = JobQueue(worker)

        def enqueue(version):
            with api.connection() as conn:
                return outbound._enqueue(conn, actor, connection, item, version)

        def claim(expected):
            claimed = queue.claim(("outbound",))
            assert claimed is not None and claimed.id == expected["id"]
            return claimed

        def make_due(job):
            assert queue.fail(job, "MOCKED_TIMEOUT")
            with psycopg.connect(dsn) as conn:
                conn.execute("UPDATE ops.jobs SET next_run_at=now() WHERE id=%s", (job.id,))

        creation = enqueue(1)
        assert "marker_token" not in creation
        assert enqueue(1)["id"] == creation["id"]
        job = claim(creation)
        with pytest.raises(RetryableJobError):
            outbound.apply_github_outbound(worker, archive, job, "test-token")
        make_due(job)
        job = claim(creation)
        outbound.apply_github_outbound(worker, archive, job, "test-token")
        assert queue.succeed(job)
        assert attempts["POST"] == 1
        with api.connection() as conn:
            linked = outbound._binding(conn, connection, item)
            assert linked["external_id"] == "55" and linked["issue_number"] == 18
            assert linked["data"]["description"] == "Original body"
            assert (
                outbound._read_job(conn, connection, job.id)["payload"]["result"]["issue_number"]
                == 18
            )
        assert enqueue(1)["id"] == creation["id"]

        with api.connection() as conn:
            conn.execute(
                "UPDATE work.work_items SET title='Revised local title',version=2 WHERE id=%s",
                (item,),
            )
        update = enqueue(2)
        job = claim(update)
        with pytest.raises(RetryableJobError):
            outbound.apply_github_outbound(worker, archive, job, "test-token")
        make_due(job)
        job = claim(update)
        outbound.apply_github_outbound(worker, archive, job, "test-token")
        assert queue.succeed(job)
        assert attempts["PATCH"] == 1

        with api.connection() as conn:
            conn.execute(
                "UPDATE work.work_items SET title='Local conflict',version=3 WHERE id=%s", (item,)
            )
        issue = {
            **issue,
            "title": "Provider conflict",
            "updated_at": (inbox_time + timedelta(seconds=2)).isoformat(),
        }
        conflict = claim(enqueue(3))
        with pytest.raises(PermanentJobError, match="GITHUB_WRITE_CONFLICT"):
            outbound.apply_github_outbound(worker, archive, conflict, "test-token")
        assert queue.fail(conflict, "GITHUB_WRITE_CONFLICT", permanent=True)
        with api.connection() as conn:
            active_conflict = conn.execute(
                """SELECT payload->'fields' FROM ops.jobs WHERE connection_id=%s
                   AND kind='conflict' AND state='awaiting_resolution'""",
                (connection,),
            ).fetchone()
            assert active_conflict[0] == ["title"]
            conn.execute(
                "UPDATE work.work_items SET title='Later title',version=4 WHERE id=%s", (item,)
            )
        denied = claim(enqueue(4))
        with api.connection() as conn:
            conn.execute(
                """UPDATE integration.connections SET sync_config=sync_config || '{"write_enabled":false}'
                   WHERE id=%s""",
                (connection,),
            )
        with pytest.raises(PermanentJobError, match="GITHUB_OUTBOUND_PERMISSION_REVOKED"):
            outbound.apply_github_outbound(worker, archive, denied, "test-token")
        assert attempts == {"POST": 1, "PATCH": 1}
        assert len(archive.objects) >= 3
