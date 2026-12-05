"""Restricted, read-only PostgreSQL connection for Agent 3 foundation tasks."""
from contextlib import contextmanager
from typing import Iterator

from config import get_settings


@contextmanager
def readonly_connection() -> Iterator[object]:
    settings = get_settings()
    if not settings.analytics_database_url:
        raise RuntimeError("ANALYTICS_DATABASE_URL is not configured.")
    if not settings.analytics_discovery_schemas:
        raise RuntimeError("ANALYTICS_DISCOVERY_SCHEMAS must list approved schemas before discovery.")
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("Install psycopg[binary] to enable PostgreSQL schema discovery.") from exc

    connection = psycopg.connect(
        settings.analytics_database_url,
        connect_timeout=5,
        application_name="acuityflow-agent3-schema-discovery",
    )
    try:
        # psycopg opens a transaction on the first statement; this must be
        # the first command so every metadata query is inside a read-only tx.
        connection.execute("SET TRANSACTION READ ONLY")
        connection.execute("SET LOCAL statement_timeout = '10s'")
        connection.execute("SET LOCAL lock_timeout = '3s'")
        yield connection
    finally:
        connection.rollback()
        connection.close()
