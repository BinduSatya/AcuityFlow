"""Grant access to native project, work, and review repositories."""

from alembic import op

revision = "0005_relational_work"
down_revision = "0004_job_queue"

SCOPED_TABLES = {
    "people.org_units": "version",
    "people.projects": "version",
    "people.memberships": "valid_to, end_reason, updated_at, version",
    "people.handovers": "accepted_at, effective_at, state, reason, updated_at, version",
    "people.handover_requirements": "",
    "work.work_items": "title, status, description, due_date, closed_at, updated_at, version",
    "work.work_assignments": "valid_to, updated_at, version",
    "work.work_links": "",
    "work.work_comments": "",
    "work.sprints": "state, started_at, closed_at, updated_at, version",
    "work.sprint_items": "removed_at, remaining_minutes, updated_at, version",
    "work.work_entries": "state, approved_by, notes, updated_at, version",
    "work.sprint_snapshots": "",
    "work.retrospectives": "state, entries, updated_at, version",
    "review.review_templates": "",
    "review.review_cycles": "state, updated_at, version",
    "review.reviews": "state, publication_id, draft_results, updated_at, version",
    "review.review_submissions": "assignee_id, answers, scores, state, submitted_at, updated_at, version",
    "review.goals": "state, progress, updated_at, version",
}
IDENTITY_READS = {"people.projects", "people.memberships", "people.handovers"}


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA work, review TO acuity_api")
    for table, columns in SCOPED_TABLES.items():
        op.execute(f"GRANT SELECT, INSERT ON {table} TO acuity_api")
        if columns:
            op.execute(f"GRANT UPDATE ({columns}) ON {table} TO acuity_api")


def downgrade() -> None:
    for table in reversed(SCOPED_TABLES):
        privileges = "INSERT, UPDATE" if table in IDENTITY_READS else "SELECT, INSERT, UPDATE"
        columns = SCOPED_TABLES[table]
        if columns:
            op.execute(f"REVOKE UPDATE ({columns}) ON {table} FROM acuity_api")
        op.execute(f"REVOKE {privileges} ON {table} FROM acuity_api")
    op.execute("REVOKE USAGE ON SCHEMA work, review FROM acuity_api")
