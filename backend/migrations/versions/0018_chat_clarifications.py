"""Store short-lived Google Chat disambiguation prompts."""

from alembic import op

revision = "0018_chat_clarifications"
down_revision = "0017_merge_native_sprint_heads"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ops.chat_clarifications (
            chat_id text PRIMARY KEY,
            account_email text NOT NULL,
            lookup jsonb NOT NULL,
            choices jsonb NOT NULL,
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ops.chat_clarifications TO acuity_api")


def downgrade() -> None:
    op.execute("DROP TABLE ops.chat_clarifications")
