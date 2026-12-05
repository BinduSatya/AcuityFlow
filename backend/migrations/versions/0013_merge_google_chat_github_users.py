"""Preserve the company merge revision after the already-applied short merge."""

from alembic import op

revision = "0013_merge_google_chat_github_users"
down_revision = "0013_merge_chat_github"


def upgrade() -> None:
    # Widen the version column before Alembic records this longer revision ID.
    op.execute("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE varchar(128)")


def downgrade() -> None:
    pass
