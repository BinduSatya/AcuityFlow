"""Add lifecycle and planning fields for native work items."""

from alembic import op

revision = "0012_ticket_management"
down_revision = "0011_github_outbound"

COLUMNS = (
    "archived_at, requirements, acceptance_criteria, priority, severity, category_id, "
    "estimate_minutes, baseline_estimate_minutes, remaining_minutes"
)


def upgrade() -> None:
    op.execute("""
        ALTER TABLE work.work_items
            ADD COLUMN archived_at timestamptz,
            ADD COLUMN requirements text,
            ADD COLUMN acceptance_criteria text,
            ADD COLUMN priority text CHECK (priority IN ('low','normal','high','urgent')),
            ADD COLUMN estimate_minutes integer CHECK (estimate_minutes BETWEEN 0 AND 600000),
            ADD COLUMN baseline_estimate_minutes integer
                CHECK (baseline_estimate_minutes BETWEEN 0 AND 600000),
            ADD COLUMN remaining_minutes integer CHECK (remaining_minutes BETWEEN 0 AND 600000)
    """)
    op.execute(f"GRANT UPDATE ({COLUMNS}) ON work.work_items TO acuity_api")
    op.execute("""
        CREATE VIEW work.v_work_item_history WITH (security_barrier=true) AS
        SELECT id,entity_kind,entity_id,entity_revision,event_type,actor_id,occurred_at,before_data,after_data
        FROM ops.history
        WHERE entity_kind IN ('work_item','work.work_items','work_assignment','work_link','sprint_item')
    """)
    op.execute("GRANT SELECT ON work.v_work_item_history TO acuity_api")
    op.execute("GRANT DELETE ON work.work_links TO acuity_api")
    op.execute("GRANT SELECT (id, login) ON integration.external_identities TO acuity_api")
    op.execute("GRANT SELECT, INSERT ON integration.external_identities TO acuity_worker")
    op.execute("GRANT SELECT, INSERT ON work.work_comments TO acuity_worker")
    op.execute(
        "GRANT UPDATE (body, edited_at, updated_at, version) ON work.work_comments TO acuity_worker"
    )
    op.execute("""
        CREATE INDEX github_comment_record ON integration.external_records(comment_id)
        WHERE kind='comment' AND comment_id IS NOT NULL
    """)
    op.execute("""
        INSERT INTO ops.settings (kind,setting_key,revision,state,config)
        SELECT 'category', code, 1, 'active', jsonb_build_object('name', name)
        FROM (VALUES ('development','Development'),('review','Review'),('meetings','Meetings'))
            AS categories(code,name)
        ON CONFLICT (kind,setting_key,revision) DO NOTHING
    """)


def downgrade() -> None:
    op.execute(f"REVOKE UPDATE ({COLUMNS}) ON work.work_items FROM acuity_api")
    op.execute("DROP INDEX integration.github_comment_record")
    op.execute(
        "REVOKE UPDATE (body, edited_at, updated_at, version) ON work.work_comments FROM acuity_worker"
    )
    op.execute("REVOKE SELECT, INSERT ON work.work_comments FROM acuity_worker")
    op.execute("REVOKE SELECT, INSERT ON integration.external_identities FROM acuity_worker")
    op.execute("REVOKE SELECT (id, login) ON integration.external_identities FROM acuity_api")
    op.execute("REVOKE DELETE ON work.work_links FROM acuity_api")
    op.execute("DROP VIEW work.v_work_item_history")
    op.execute("""
        ALTER TABLE work.work_items DROP COLUMN archived_at, DROP COLUMN requirements,
            DROP COLUMN acceptance_criteria, DROP COLUMN priority, DROP COLUMN estimate_minutes,
            DROP COLUMN baseline_estimate_minutes, DROP COLUMN remaining_minutes
    """)
