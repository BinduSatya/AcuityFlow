"""Grant the worker least-privilege access to capture native sprint snapshots."""

from alembic import op

revision = "0016_native_sprint_snapshots"
down_revision = "0015_native_organisation_scope"

WORKER_READS = {
    # Tenant scoping for worker-generated recipient reports.
    "people.projects": "organisation_id",
    "people.users": "organisation_id",
    "work.sprints": "id, project_id, state, start_date, end_date",
    "work.sprint_items": "id, sprint_id, item_id, removed_at, remaining_minutes",
    "work.work_entries": "sprint_id, minutes, state",
    "work.sprint_snapshots": "id, sprint_id, business_date, scope, user_id, revision, completed_count, remaining_minutes, logged_minutes, capacity_minutes, metrics",
}


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA people, work TO acuity_worker")
    for table, columns in WORKER_READS.items():
        op.execute(f"GRANT SELECT ({columns}) ON {table} TO acuity_worker")
    op.execute(
        """GRANT INSERT (sprint_id, business_date, scope, revision, completed_count,
           remaining_minutes, logged_minutes, capacity_minutes, metrics)
           ON work.sprint_snapshots TO acuity_worker"""
    )


def downgrade() -> None:
    op.execute(
        """REVOKE INSERT (sprint_id, business_date, scope, revision, completed_count,
           remaining_minutes, logged_minutes, capacity_minutes, metrics)
           ON work.sprint_snapshots FROM acuity_worker"""
    )
    for table, columns in WORKER_READS.items():
        op.execute(f"REVOKE SELECT ({columns}) ON {table} FROM acuity_worker")
    # Restore the column grants issued before this migration.
    op.execute(
        "GRANT SELECT (id, project_id, state, end_date, name) ON work.sprints TO acuity_worker"
    )
    op.execute(
        "GRANT SELECT (project_id, sprint_id, item_id, added_at, removed_at) "
        "ON work.sprint_items TO acuity_worker"
    )
    op.execute(
        "GRANT SELECT (user_id, project_id, kind, business_date, state) "
        "ON work.work_entries TO acuity_worker"
    )
