"""Native organisation boundaries are enforced by project scope and relational keys."""

import os
from uuid import uuid4

import pytest
from fastapi import HTTPException


def test_foreign_organisation_project_is_not_visible_to_admin():
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg
    from psycopg.rows import dict_row

    from app.relational_identity import NativeActor
    from app.relational_work import project_scope

    token = uuid4().hex
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        organisation_id = conn.execute(
            "INSERT INTO people.organisations (slug,name) VALUES (%s,%s) RETURNING id",
            (f"tenant-{token}", "Isolation test tenant"),
        ).fetchone()["id"]
        department_id = conn.execute(
            """INSERT INTO people.org_units (organisation_id,kind,code,name,status)
               VALUES (%s,'department',%s,'Isolation test','active') RETURNING id""",
            (organisation_id, token),
        ).fetchone()["id"]
        project_id = conn.execute(
            """INSERT INTO people.projects
               (organisation_id,department_id,code,name,status,timezone)
               VALUES (%s,%s,%s,'Isolation test','active','UTC') RETURNING id""",
            (organisation_id, department_id, token),
        ).fetchone()["id"]
        actor = NativeActor(
            uuid4(), "other@example.test", "Other tenant admin", ("ADMIN",), (), uuid4()
        )
        with pytest.raises(HTTPException) as error:
            project_scope(conn, actor, project_id)
        assert error.value.status_code == 404
        conn.rollback()


def test_project_department_must_belong_to_same_organisation():
    dsn = os.getenv("ACUITY_TEST_JOB_DATABASE_URL")
    if not dsn:
        pytest.skip("Set ACUITY_TEST_JOB_DATABASE_URL to a disposable migrated database")

    import psycopg

    token = uuid4().hex
    with psycopg.connect(dsn) as conn:
        first = conn.execute(
            "INSERT INTO people.organisations (slug,name) VALUES (%s,%s) RETURNING id",
            (f"tenant-a-{token}", "First tenant"),
        ).fetchone()[0]
        second = conn.execute(
            "INSERT INTO people.organisations (slug,name) VALUES (%s,%s) RETURNING id",
            (f"tenant-b-{token}", "Second tenant"),
        ).fetchone()[0]
        department = conn.execute(
            """INSERT INTO people.org_units (organisation_id,kind,code,name,status)
               VALUES (%s,'department',%s,'First','active') RETURNING id""",
            (first, token),
        ).fetchone()[0]
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                """INSERT INTO people.projects
                   (organisation_id,department_id,code,name,status,timezone)
                   VALUES (%s,%s,%s,'Cross tenant','active','UTC')""",
                (second, department, token),
            )
        conn.rollback()
