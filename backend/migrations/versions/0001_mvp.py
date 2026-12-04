"""Create the 40-table PostgreSQL MVP baseline."""

from pathlib import Path

import sqlparse
from alembic import op

revision = "0001_mvp"
down_revision = None

SCHEMAS = ("people", "work", "integration", "review", "intelligence", "ops")


def upgrade() -> None:
    connection = op.get_bind()
    for extension in ("vector", "pgcrypto", "btree_gist"):
        if not connection.exec_driver_sql(
            "SELECT EXISTS (SELECT FROM pg_extension WHERE extname = %s)", (extension,)
        ).scalar_one():
            raise RuntimeError(f"Install PostgreSQL extension {extension} before migrating")

    ddl = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    for statement in sqlparse.split(ddl):
        connection.exec_driver_sql(statement)


def downgrade() -> None:
    for schema in reversed(SCHEMAS):
        op.execute(f"DROP SCHEMA {schema} CASCADE")
