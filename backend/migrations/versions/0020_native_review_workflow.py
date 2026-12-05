"""Store native review stage dates and audited workflow exceptions."""

from alembic import op

revision = "0020_native_review_workflow"
down_revision = "0019_sprint_member_plans"

STAGES = ("self", "feedback", "formal")


def upgrade():
    for stage in STAGES:
        op.execute(f"ALTER TABLE review.review_cycles ADD COLUMN {stage}_deadline timestamptz")
        op.execute(f"ALTER TABLE review.reviews ADD COLUMN {stage}_deadline timestamptz")
    op.execute("""
        ALTER TABLE review.reviews ADD COLUMN self_waived_reason text,
            ADD COLUMN feedback_waived_reason text;
        GRANT UPDATE (self_deadline, feedback_deadline, formal_deadline,
            self_waived_reason, feedback_waived_reason) ON review.reviews TO acuity_api;
        GRANT UPDATE (deadline, rationale, access_scope, author_id) ON review.review_submissions TO acuity_api;
        GRANT SELECT (deadline) ON review.review_submissions TO acuity_worker;
        CREATE INDEX review_submissions_workflow_idx
          ON review.review_submissions (review_id, kind, state, revision DESC);
    """)


def downgrade():
    op.execute("""
        DROP INDEX review.review_submissions_workflow_idx;
        REVOKE SELECT (deadline) ON review.review_submissions FROM acuity_worker;
        REVOKE UPDATE (deadline, rationale, access_scope, author_id) ON review.review_submissions FROM acuity_api;
        ALTER TABLE review.reviews DROP COLUMN self_waived_reason,
            DROP COLUMN feedback_waived_reason;
    """)
    for stage in reversed(STAGES):
        op.execute(f"ALTER TABLE review.reviews DROP COLUMN {stage}_deadline")
        op.execute(f"ALTER TABLE review.review_cycles DROP COLUMN {stage}_deadline")
