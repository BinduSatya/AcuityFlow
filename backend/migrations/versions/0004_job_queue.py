"""Add lease invariants and runtime privileges for durable jobs."""

from alembic import op

revision = "0004_job_queue"
down_revision = "0003_relational_identity"

INSERT_COLUMNS = (
    "kind, dedupe_key, payload, next_run_at, max_attempts, "
    "parent_id, connection_id, notification_id, report_id"
)
UPDATE_COLUMNS = (
    "state, payload, attempts, next_run_at, lease_until, lease_token, "
    "last_error, completed_at, updated_at, version"
)


def upgrade() -> None:
    op.execute("""
        ALTER TABLE ops.jobs
            ALTER COLUMN state SET DEFAULT 'pending',
            ADD CONSTRAINT jobs_valid_state
                CHECK (state IN ('pending', 'running', 'succeeded', 'dead', 'awaiting_resolution')),
            ADD CONSTRAINT jobs_payload_object CHECK (jsonb_typeof(payload) = 'object'),
            ADD CONSTRAINT jobs_attempts_budget CHECK (attempts <= max_attempts),
            ADD CONSTRAINT jobs_lease_shape CHECK (
                (state = 'running' AND lease_until IS NOT NULL AND lease_token IS NOT NULL)
                OR (state <> 'running' AND lease_until IS NULL AND lease_token IS NULL)
            ),
            ADD CONSTRAINT jobs_completion_shape CHECK (
                (state IN ('succeeded', 'dead')) = (completed_at IS NOT NULL)
            )
    """)
    op.execute("GRANT USAGE ON SCHEMA ops TO acuity_api, acuity_worker")
    op.execute("GRANT SELECT ON ops.jobs TO acuity_api, acuity_worker")
    op.execute(f"GRANT INSERT ({INSERT_COLUMNS}) ON ops.jobs TO acuity_api, acuity_worker")
    op.execute(f"GRANT UPDATE ({UPDATE_COLUMNS}) ON ops.jobs TO acuity_worker")


def downgrade() -> None:
    op.execute(f"REVOKE UPDATE ({UPDATE_COLUMNS}) ON ops.jobs FROM acuity_worker")
    op.execute(f"REVOKE INSERT ({INSERT_COLUMNS}) ON ops.jobs FROM acuity_api, acuity_worker")
    op.execute("REVOKE SELECT ON ops.jobs FROM acuity_api, acuity_worker")
    op.execute("REVOKE USAGE ON SCHEMA ops FROM acuity_worker")
    op.execute("""
        ALTER TABLE ops.jobs
            DROP CONSTRAINT jobs_completion_shape,
            DROP CONSTRAINT jobs_lease_shape,
            DROP CONSTRAINT jobs_attempts_budget,
            DROP CONSTRAINT jobs_payload_object,
            DROP CONSTRAINT jobs_valid_state,
            ALTER COLUMN state DROP DEFAULT
    """)
