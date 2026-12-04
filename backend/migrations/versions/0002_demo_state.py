"""Provide PostgreSQL storage for the existing demo API."""

from alembic import op

revision = "0002_demo_state"
down_revision = "0001_mvp"


def upgrade() -> None:
    op.execute("CREATE SCHEMA demo_runtime")
    op.execute("""
        CREATE TABLE demo_runtime.state (
            id boolean PRIMARY KEY DEFAULT true CHECK (id),
            document jsonb NOT NULL CHECK (
                document ? 'metadata' AND jsonb_typeof(document->'metadata') = 'object'
                AND document ? 'tables' AND jsonb_typeof(document->'tables') = 'object'
            )
        )
    """)
    op.execute("GRANT USAGE ON SCHEMA demo_runtime TO acuity_api, acuity_worker")
    op.execute("GRANT SELECT, UPDATE (document) ON demo_runtime.state TO acuity_api, acuity_worker")
    op.execute("GRANT INSERT ON demo_runtime.state TO acuity_api")


def downgrade() -> None:
    op.execute("DROP TABLE demo_runtime.state")
    op.execute("DROP SCHEMA demo_runtime")
