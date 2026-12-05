"""Canonical identity checks against a disposable, migrated PostgreSQL database."""

import os
from uuid import uuid4

import pytest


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
