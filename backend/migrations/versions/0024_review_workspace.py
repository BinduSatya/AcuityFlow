"""Grant access for role-scoped review suggestions and review deadline reminders."""

from alembic import op

revision = "0024_review_workspace"
down_revision = "0023_canonical_github"

WORKER_READS = {
    "review.reviews": (
        "admin_id, publication_id, self_deadline, feedback_deadline, formal_deadline, "
        "self_waived_reason"
    ),
    "review.review_cycles": "name, self_deadline, feedback_deadline, formal_deadline",
    "review.review_submissions": "parent_id",
}
API_AI_UPDATES = "state, feedback, updated_at, version"


def upgrade() -> None:
    op.execute("GRANT SELECT, INSERT ON intelligence.ai_outputs TO acuity_api")
    op.execute(f"GRANT UPDATE ({API_AI_UPDATES}) ON intelligence.ai_outputs TO acuity_api")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ai_outputs_review_idx ON intelligence.ai_outputs "
        "(review_id, generated_at DESC) WHERE review_id IS NOT NULL"
    )
    for table, columns in WORKER_READS.items():
        op.execute(f"GRANT SELECT ({columns}) ON {table} TO acuity_worker")


def downgrade() -> None:
    for table, columns in WORKER_READS.items():
        op.execute(f"REVOKE SELECT ({columns}) ON {table} FROM acuity_worker")
    op.execute("DROP INDEX IF EXISTS intelligence.ai_outputs_review_idx")
    op.execute(f"REVOKE UPDATE ({API_AI_UPDATES}) ON intelligence.ai_outputs FROM acuity_api")
    op.execute("REVOKE SELECT, INSERT ON intelligence.ai_outputs FROM acuity_api")
