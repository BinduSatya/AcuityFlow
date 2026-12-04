"""Persist issue reconciliation cursors and index GitHub polling jobs."""

from alembic import op

revision = "0010_github_poll"
down_revision = "0009_native_dashboards"


def upgrade() -> None:
    op.execute("ALTER TABLE integration.connections ADD COLUMN issues_polled_through timestamptz")
    op.execute("GRANT UPDATE (issues_polled_through) ON integration.connections TO acuity_worker")
    op.execute(
        "GRANT UPDATE (sync_config, updated_at, version) ON integration.connections TO acuity_api"
    )
    op.execute("""
        CREATE INDEX github_issue_poll_jobs_idx ON ops.jobs (connection_id, created_at DESC, id DESC)
        WHERE kind = 'scheduled' AND payload->>'task' = 'native_github_poll_page'
    """)


def downgrade() -> None:
    op.execute(
        "REVOKE UPDATE (sync_config, updated_at, version) ON integration.connections FROM acuity_api"
    )
    op.execute("DROP INDEX ops.github_issue_poll_jobs_idx")
    op.execute("ALTER TABLE integration.connections DROP COLUMN issues_polled_through")
