"""Track assignment events and delivery attempts for private Google Chat notifications."""

from alembic import op

revision = "0012_google_chat"
down_revision = "0011_github_outbound"

WORKER_READS = {
    "people.users": "email, display_name",
    "work.work_assignments": "id, item_id, user_id, valid_from, valid_to",
    "work.sprints": "id, project_id, state, end_date, name",
    "work.sprint_items": "project_id, sprint_id, item_id, added_at, removed_at",
    "review.review_cycles": "id, state, deadline",
    "review.reviews": "id, cycle_id, employee_id, state",
    "review.review_submissions": "id, review_id, kind, state, assignee_id, project_id",
}


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ops.google_chat_deliveries (
            event_key text PRIMARY KEY,
            assignment_id uuid REFERENCES work.work_assignments(id) ON DELETE CASCADE,
            retry_at timestamptz NOT NULL DEFAULT '-infinity',
            sent_at timestamptz
        )
    """)
    op.execute("""
        CREATE INDEX google_chat_pending_assignments
            ON ops.google_chat_deliveries (retry_at, assignment_id)
            WHERE assignment_id IS NOT NULL AND sent_at IS NULL
    """)
    op.execute("""
        CREATE FUNCTION ops.record_google_chat_assignment()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
        AS $$
        BEGIN
            INSERT INTO ops.google_chat_deliveries (event_key, assignment_id)
            VALUES ('assignment:' || NEW.id, NEW.id);
            RETURN NEW;
        END;
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION ops.record_google_chat_assignment() FROM PUBLIC")
    op.execute("""
        CREATE TRIGGER record_google_chat_assignment AFTER INSERT ON work.work_assignments
        FOR EACH ROW EXECUTE FUNCTION ops.record_google_chat_assignment()
    """)
    op.execute("GRANT USAGE ON SCHEMA review TO acuity_worker")
    op.execute("GRANT SELECT, INSERT, UPDATE ON ops.google_chat_deliveries TO acuity_worker")
    for table, columns in WORKER_READS.items():
        op.execute(f"GRANT SELECT ({columns}) ON {table} TO acuity_worker")


def downgrade() -> None:
    for table, columns in WORKER_READS.items():
        op.execute(f"REVOKE SELECT ({columns}) ON {table} FROM acuity_worker")
    op.execute("REVOKE USAGE ON SCHEMA review FROM acuity_worker")
    op.execute("DROP TRIGGER record_google_chat_assignment ON work.work_assignments")
    op.execute("DROP FUNCTION ops.record_google_chat_assignment()")
    op.execute("DROP TABLE ops.google_chat_deliveries")
