"""Canonical identity checks against a disposable, migrated PostgreSQL database."""

import os
from uuid import uuid4

import httpx
import pytest


def test_login_stays_available_when_sync_queue_fails(monkeypatch) -> None:
    from app import canonical_github_sync as sync

    class Pool:
        def connection(self):
            raise RuntimeError("queue unavailable")

    sync.queue_login_sync(Pool(), uuid4())


def test_issue_and_pull_responses_share_one_row() -> None:
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg

    from app.canonical_github_sync import _upsert_item

    github_id = uuid4().int % (2**60) + 1
    issue_id = uuid4().int % (2**60) + 1
    pull_id = uuid4().int % (2**60) + 1
    issue = {
        "id": issue_id, "number": 7, "title": "Review this", "body": "Description",
        "state": "open", "updated_at": "2026-12-06T10:00:00Z",
        "pull_request": {"url": "https://api.github.com/pulls/7"},
    }
    pull = {
        "id": pull_id, "number": 7, "title": "Review this", "body": "Description",
        "state": "open", "updated_at": "2026-12-06T10:00:00Z",
    }
    with psycopg.connect(dsn) as conn:
        try:
            conn.execute(
                """INSERT INTO integration.github_repositories
                   (github_id,full_name,owner_login) VALUES (%s,'fixture/canonical','fixture')""",
                (github_id,),
            )
            first = _upsert_item(conn, github_id, issue, "issues")
            second = _upsert_item(conn, github_id, pull, "pulls")
            third = _upsert_item(conn, github_id, issue, "issues")
            assert first == second == third
            rows = conn.execute(
                """SELECT github_issue_id,github_pull_id,kind FROM integration.github_items
                   WHERE repository_id=%s""", (github_id,)
            ).fetchall()
            assert rows == [(issue_id, pull_id, "pull_request")]
        finally:
            conn.rollback()


def test_two_users_share_canonical_records(monkeypatch) -> None:
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    from psycopg_pool import ConnectionPool

    from app import canonical_github_sync as sync

    repository_id = uuid4().int % (2**60) + 1
    users = [uuid4(), uuid4()]
    repo = {"id": repository_id, "fullName": "fixture/demo", "private": True,
            "hasIssues": True, "url": "https://github.com/fixture/demo",
            "installationId": 99}

    def respond(request):
        path = request.url.path
        if path == "/repos/fixture/demo":
            return httpx.Response(200, json={"id": repository_id})
        if path == "/repos/fixture/demo/issues":
            return httpx.Response(200, json=[
                {"id": 10001, "number": 5, "title": "Issue", "body": "Issue body",
                 "state": "open", "updated_at": "2026-12-06T10:00:00Z"},
                {"id": 10002, "number": 7, "title": "PR", "body": "PR body",
                 "state": "open", "updated_at": "2026-12-06T10:00:00Z",
                 "pull_request": {"url": "https://api.github.com/pulls/7"}},
            ])
        if path == "/repos/fixture/demo/pulls":
            return httpx.Response(200, json=[
                {"id": 20002, "number": 7, "title": "PR", "body": "PR body",
                 "state": "open", "updated_at": "2026-12-06T10:00:00Z"},
            ])
        if path == "/repos/fixture/demo/issues/comments":
            return httpx.Response(200, json=[
                {"id": 30001, "issue_url": "https://api.github.com/repos/fixture/demo/issues/5",
                 "body": "Comment", "updated_at": "2026-12-06T10:01:00Z"},
            ])
        if path == "/repos/fixture/demo/issues/11":
            return httpx.Response(200, json={
                "id": 10011, "number": 11, "title": "Older issue", "body": None,
                "state": "closed", "updated_at": "2026-12-05T10:00:00Z",
            })
        if path == "/repos/fixture/demo/pulls/comments":
            return httpx.Response(200, json=[])
        if path == "/repos/fixture/demo/pulls/7/reviews":
            return httpx.Response(200, json=[{"id": 40001, "state": "APPROVED"}])
        raise AssertionError(f"Unexpected GitHub request: {path}")

    monkeypatch.setattr(sync, "accessible_repositories", lambda _token: [repo])
    monkeypatch.setattr(sync, "_client", lambda _token: httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(respond)))

    with ConnectionPool(dsn, min_size=1, max_size=3) as pool:
        try:
            with pool.connection() as conn:
                for user_id in users:
                    conn.execute(
                        """INSERT INTO people.users (id,employee_no,display_name,status)
                           VALUES (%s,%s,'Fixture','active')""",
                        (user_id, f"github-test-{user_id}"),
                    )
            for user_id in users:
                sync._discover(pool, user_id, "test-token")
                for kind in sync.DATA_TYPES:
                    sync._sync_repository(pool, user_id, repository_id, kind, None, "test-token")
            with sync._client("test-token") as client, pool.connection() as conn:
                sync._store_comment(conn, client, repository_id, repo["fullName"], {
                    "id": 30011,
                    "issue_url": "https://api.github.com/repos/fixture/demo/issues/11",
                    "body": "Older issue comment", "updated_at": "2026-12-06T10:01:00Z",
                }, "conversation")
            with pool.connection() as conn:
                assert conn.execute(
                    "SELECT count(*) FROM integration.github_repository_access WHERE repository_id=%s",
                    (repository_id,),
                ).fetchone()[0] == 2
                assert conn.execute(
                    "SELECT count(*) FROM integration.github_items WHERE repository_id=%s",
                    (repository_id,),
                ).fetchone()[0] == 3
                assert conn.execute(
                    """SELECT github_issue_id,github_pull_id,kind FROM integration.github_items
                       WHERE repository_id=%s AND number=7""",
                    (repository_id,),
                ).fetchone() == (10002, 20002, "pull_request")
                assert conn.execute(
                    """SELECT count(*) FROM integration.github_comments c
                       JOIN integration.github_items i ON i.id=c.item_id
                       WHERE i.repository_id=%s""",
                    (repository_id,),
                ).fetchone()[0] == 2
                assert conn.execute(
                    """SELECT count(*) FROM integration.github_reviews v
                       JOIN integration.github_items i ON i.id=v.item_id
                       WHERE i.repository_id=%s""",
                    (repository_id,),
                ).fetchone()[0] == 1
        finally:
            with pool.connection() as conn:
                conn.execute("DELETE FROM integration.github_sync_state WHERE scope_key=%s",
                             (str(repository_id),))
                conn.execute("""DELETE FROM integration.github_comments WHERE item_id IN
                           (SELECT id FROM integration.github_items WHERE repository_id=%s)""",
                             (repository_id,))
                conn.execute("""DELETE FROM integration.github_reviews WHERE item_id IN
                           (SELECT id FROM integration.github_items WHERE repository_id=%s)""",
                             (repository_id,))
                conn.execute("DELETE FROM integration.github_items WHERE repository_id=%s",
                             (repository_id,))
                conn.execute("DELETE FROM integration.github_repository_access WHERE repository_id=%s",
                             (repository_id,))
                conn.execute("DELETE FROM integration.github_repositories WHERE github_id=%s",
                             (repository_id,))
                conn.execute("DELETE FROM people.users WHERE id=ANY(%s::uuid[])", (users,))
