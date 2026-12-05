"""Merge Google Chat delivery and native GitHub user migrations."""

from alembic import op

revision = "0013_merge_google_chat_github_users"
down_revision = ("0012_google_chat", "0012_github_users")


def upgrade() -> None:
    # Alembic uses varchar(32) by default, and this revision ID is longer.
    op.execute("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE varchar(128)")


def downgrade() -> None:
    pass
