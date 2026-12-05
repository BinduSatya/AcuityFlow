"""Verify the legacy issue cleanup can be upgraded and reversed with real data."""

import os
from uuid import uuid4

import pytest


def test_binding_cleanup_keeps_conflict_marker_and_restores_legacy_projection(monkeypatch):
    dsn = os.getenv("ACUITY_TEST_GITHUB_MIGRATION_DATABASE_URL")
    if not dsn:
        pytest.skip("Use a disposable database for this migration round trip")

    import psycopg
    from alembic import command
    from alembic.config import Config
    from psycopg.types.json import Jsonb

    from app.github_field_fingerprints import field_changed, same_fields

    monkeypatch.setenv("DATABASE_URL", dsn)
    migration = Config("alembic.ini")
    user_id, department_id, project_id = uuid4(), uuid4(), uuid4()
    connection_id, parent_id, native_id, record_id = uuid4(), uuid4(), uuid4(), uuid4()
    repository_id = uuid4().int % (2**60) + 1
    issue_id = uuid4().int % (2**60) + 1
    fields = {"title": "Issue é", "description": "Body", "state": "open"}
    command.downgrade(migration, "0026_org_project_management")
    try:
        with psycopg.connect(dsn) as conn:
            conn.execute(
                "INSERT INTO people.users (id,employee_no,display_name,status) VALUES (%s,%s,'Fixture','active')",
                (user_id, str(user_id)),
            )
            conn.execute(
                """INSERT INTO people.org_units (id,code,name,kind,status)
                   VALUES (%s,%s,'Fixture','department','active')""",
                (department_id, str(department_id)),
            )
            conn.execute(
                """INSERT INTO people.projects (id,department_id,code,name,status,timezone)
                   VALUES (%s,%s,%s,'Fixture','active','UTC')""",
                (project_id, department_id, str(project_id)),
            )
            conn.execute(
                """INSERT INTO integration.connections
                   (id,provider,account_key,secret_ref,state)
                   VALUES (%s,'github',%s,'GITHUB_TOKEN','active')""",
                (connection_id, str(connection_id)),
            )
            conn.execute(
                """INSERT INTO integration.external_records
                   (id,connection_id,kind,external_id,project_id,title,state,synced_at)
                   VALUES (%s,%s,'repository',%s,%s,'fixture/repo','active',now())""",
                (parent_id, connection_id, str(repository_id), project_id),
            )
            conn.execute(
                """INSERT INTO integration.github_repositories
                   (github_id,full_name,owner_login) VALUES (%s,'fixture/repo','fixture')""",
                (repository_id,),
            )
            canonical_id = conn.execute(
                """INSERT INTO integration.github_items
                   (repository_id,number,kind,github_issue_id,title,body,state)
                   VALUES (%s,7,'issue',%s,%s,%s,'open') RETURNING id""",
                (repository_id, issue_id, fields["title"], fields["description"]),
            ).fetchone()[0]
            conn.execute(
                """INSERT INTO work.work_items
                   (id,project_id,kind,title,description,status,creator_id,github_item_id)
                   VALUES (%s,%s,'ticket',%s,%s,'open',%s,%s)""",
                (native_id, project_id, fields["title"], fields["description"],
                 user_id, canonical_id),
            )
            conn.execute(
                """INSERT INTO integration.external_records
                   (id,connection_id,kind,external_id,parent_id,project_id,item_id,
                    issue_number,title,state,synced_at,data,agreed_data)
                   VALUES (%s,%s,'issue',%s,%s,%s,%s,7,%s,'open',now(),%s,%s)""",
                (record_id, connection_id, str(issue_id), parent_id, project_id,
                 native_id, fields["title"], Jsonb(fields), Jsonb(fields)),
            )

        command.upgrade(migration, "head")
        with psycopg.connect(dsn) as conn:
            title, state, marker, agreed = conn.execute(
                "SELECT title,state,data,agreed_data FROM integration.external_records WHERE id=%s",
                (record_id,),
            ).fetchone()
            assert title is None and state is None
            assert same_fields(marker, fields)
            assert not field_changed(marker, "title", fields["title"])
            assert field_changed(marker, "title", "Changed")
            assert agreed == fields

        command.downgrade(migration, "0026_org_project_management")
        with psycopg.connect(dsn) as conn:
            title, state, data = conn.execute(
                "SELECT title,state,data FROM integration.external_records WHERE id=%s",
                (record_id,),
            ).fetchone()
            assert (title, state, data) == (fields["title"], "open", fields)
    finally:
        command.upgrade(migration, "head")
        with psycopg.connect(dsn) as conn:
            conn.execute("DELETE FROM integration.external_records WHERE id=%s", (record_id,))
            conn.execute("DELETE FROM work.work_items WHERE id=%s", (native_id,))
            conn.execute("DELETE FROM integration.github_items WHERE id=%s", (canonical_id,))
            conn.execute("DELETE FROM integration.github_repositories WHERE github_id=%s", (repository_id,))
            conn.execute("DELETE FROM integration.external_records WHERE id=%s", (parent_id,))
            conn.execute("DELETE FROM integration.connections WHERE id=%s", (connection_id,))
            conn.execute("DELETE FROM people.projects WHERE id=%s", (project_id,))
            conn.execute("DELETE FROM people.org_units WHERE id=%s", (department_id,))
            conn.execute("DELETE FROM people.users WHERE id=%s", (user_id,))
