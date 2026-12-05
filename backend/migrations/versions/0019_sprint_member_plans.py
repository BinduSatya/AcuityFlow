"""Store per-member sprint bandwidth and leave days for the burndown worksheet."""

from alembic import op

revision = "0019_sprint_member_plans"
down_revision = "0018_sprint_progress"

# The worker builds the daily sprint summary with the same queries as the dashboard.
# Only columns that no earlier migration grants are listed, so downgrade can revoke them.
WORKER_READS = {
    "work.sprints": "capacity_rules, started_at, planning_baseline",
    "work.sprint_items": (
        "created_at, updated_at, version, initial_minutes, metrics, estimate_minutes, "
        "predecessor_id, entry_kind"
    ),
    "work.work_entries": "details",
}


def upgrade():
    op.execute("""
        CREATE TABLE work.sprint_member_plans (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            sprint_id uuid NOT NULL REFERENCES work.sprints(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES people.users(id),
            bandwidth_percent numeric(5,2) CHECK (bandwidth_percent BETWEEN 0 AND 100),
            planned_leave_days numeric(5,2) CHECK (planned_leave_days BETWEEN 0 AND 367),
            unplanned_leave_days numeric(5,2) CHECK (unplanned_leave_days BETWEEN 0 AND 367),
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES people.users(id),
            UNIQUE (sprint_id, user_id)
        );
        GRANT SELECT, INSERT ON work.sprint_member_plans TO acuity_api;
        GRANT UPDATE (bandwidth_percent, planned_leave_days, unplanned_leave_days, version,
            updated_at, updated_by) ON work.sprint_member_plans TO acuity_api;
        GRANT SELECT ON work.sprint_member_plans TO acuity_worker
    """)
    for table, columns in WORKER_READS.items():
        op.execute(f"GRANT SELECT ({columns}) ON {table} TO acuity_worker")


def downgrade():
    for table, columns in WORKER_READS.items():
        op.execute(f"REVOKE SELECT ({columns}) ON {table} FROM acuity_worker")
    op.execute("DROP TABLE work.sprint_member_plans")
