"""Canonical GitHub projections against a disposable migrated database."""

import os
from uuid import uuid4

import pytest


def test_cached_views_show_one_item_and_comment_per_identity() -> None:
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg
    from psycopg.types.json import Jsonb

    from app import canonical_github_reads as reads

    user_id = uuid4()
    repository_id = uuid4().int % (2**60) + 1
    with psycopg.connect(dsn) as conn:
        try:
            conn.execute(
                """INSERT INTO people.users (id,employee_no,display_name,status)
                   VALUES (%s,%s,'Fixture','active')""",
                (user_id, f"github-reads-{user_id}"),
            )
            conn.execute(
                "INSERT INTO integration.github_users (user_id,github_id,login) VALUES (%s,88,'fixture')",
                (user_id,),
            )
            conn.execute(
                """INSERT INTO integration.github_repositories
                   (github_id,full_name,owner_login) VALUES (%s,'fixture/repo','fixture')""",
                (repository_id,),
            )
            issue_id = conn.execute(
                """INSERT INTO integration.github_items
                   (repository_id,number,kind,github_issue_id,title,body,state,
                    author_github_id,data)
                   VALUES (%s,3,'issue',301,'Issue','Body','open',88,%s) RETURNING id""",
                (repository_id, Jsonb({"assignees": []})),
            ).fetchone()[0]
            conn.execute(
                """INSERT INTO integration.github_items
                   (repository_id,number,kind,github_issue_id,github_pull_id,title,state,data)
                   VALUES (%s,4,'pull_request',401,501,'PR','open',%s)""",
                (repository_id, Jsonb({"pull_request": {}})),
            )
            conn.execute(
                """INSERT INTO integration.github_comments
                   (item_id,github_id,kind,author_login,body)
                   VALUES (%s,601,'conversation','reviewer','Looks good')""",
                (issue_id,),
            )
            issues = reads.repository_items(conn, repository_id, "issues")
            pulls = reads.repository_items(conn, repository_id, "pulls")
            assert [(item["id"], item["number"]) for item in issues] == [(301, 3)]
            assert [(item["id"], item["number"]) for item in pulls] == [(501, 4)]
            assert reads.repository_comments(conn, repository_id, 3) == [
                {"id": 601, "body": "Looks good", "user": {"login": "reviewer"}}
            ]
            personal = reads.personal_work(conn, user_id, [repository_id], "issues", 1)
            assert [item["id"] for item in personal["items"]] == [301]
            assert personal["hasMore"] is False
        finally:
            conn.rollback()
