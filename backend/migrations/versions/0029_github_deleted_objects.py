"""Track GitHub reviews and Project items removed by complete reconciliation."""

from alembic import op

revision = "0029_github_deleted_objects"
down_revision = "0028_github_payload_compaction"


def upgrade() -> None:
    op.execute("ALTER TABLE integration.github_reviews ADD COLUMN deleted_at timestamptz")
    op.execute("ALTER TABLE integration.github_project_items ADD COLUMN deleted_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE integration.github_project_items DROP COLUMN deleted_at")
    op.execute("ALTER TABLE integration.github_reviews DROP COLUMN deleted_at")
