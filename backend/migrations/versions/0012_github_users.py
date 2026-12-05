"""Native GitHub user authorizations, separate from repository connections."""

from alembic import op

revision = "0012_github_users"
down_revision = "0011_github_outbound"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE integration.github_users (
            user_id uuid PRIMARY KEY REFERENCES people.users(id) ON DELETE CASCADE,
            github_id bigint NOT NULL UNIQUE CHECK (github_id > 0),
            login text NOT NULL,
            access_token bytea,
            refresh_token bytea,
            access_expires_at timestamptz,
            refresh_expires_at timestamptz,
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON integration.github_users TO acuity_api")


def downgrade() -> None:
    op.execute("DROP TABLE integration.github_users")
