"""Read physical PostgreSQL metadata from explicitly approved objects only."""
import json
from pathlib import Path
from typing import Any

from config import get_settings
from services.analytics.database_client import readonly_connection


def _approved_schemas() -> list[str]:
    schemas = get_settings().analytics_discovery_schemas
    forbidden = [name for name in schemas if name in {"pg_catalog", "information_schema"} or name.startswith("pg_")]
    if forbidden:
        raise ValueError("System PostgreSQL schemas cannot be included in analytics discovery.")
    return schemas


def _domains() -> dict[str, dict[str, list[str]]]:
    path = Path(__file__).resolve().parents[2] / "config" / "analytics_domains.json"
    return json.loads(path.read_text(encoding="utf-8"))


def approved_tables() -> dict[str, list[str]]:
    schemas = set(_approved_schemas())
    return {
        schema: names
        for domain in _domains().values()
        for schema, names in domain.items()
        if schema in schemas
    }


def list_domains() -> list[dict[str, Any]]:
    """Lightweight domain inventory before requesting physical table details."""
    schemas = set(_approved_schemas())
    return [
        {"domain": domain, "tables": [f"{schema}.{table}" for schema, names in mapping.items() if schema in schemas for table in names]}
        for domain, mapping in _domains().items()
    ]


def discovery_status() -> dict[str, Any]:
    settings = get_settings()
    try:
        approved_schemas = _approved_schemas()
        schema_error = None
    except ValueError as exc:
        approved_schemas = []
        schema_error = str(exc)
    if schema_error:
        message = schema_error
    elif not settings.analytics_database_url:
        message = "Configure PostgreSQL host, port, database, username, and password before discovery."
    elif not approved_schemas:
        message = "Connection settings are present. Set ANALYTICS_DISCOVERY_SCHEMAS to the approved schema names; connectivity is checked when you start discovery."
    else:
        message = "Connection settings and schema allowlist are present. Connectivity is checked when you start discovery."
    return {
        "database_configured": bool(settings.analytics_database_url),
        "schema_allowlist_configured": bool(approved_schemas) and schema_error is None,
        "approved_schemas": approved_schemas,
        "read_only": True,
        "stage": "3A_database_foundation",
        "message": message,
    }


def discover_schema(domain: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    approved_schemas = _approved_schemas()
    allowed = approved_tables()
    if domain is not None:
        domains = _domains()
        if domain not in domains:
            raise ValueError("Unknown analytics domain.")
        allowed = {schema: names for schema, names in domains[domain].items() if schema in approved_schemas}
    with readonly_connection() as connection:
        identity = connection.execute(
            "SELECT current_database(), current_user, current_setting('transaction_read_only')"
        ).fetchone()
        if identity[2] != "on":
            raise RuntimeError("PostgreSQL did not confirm a read-only transaction.")
        existing_schemas = {
            row[0]
            for row in connection.execute(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = ANY(%s)",
                (approved_schemas,),
            ).fetchall()
        }
        tables = connection.execute(
            """
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = ANY(%s)
              AND table_type IN ('BASE TABLE', 'VIEW', 'FOREIGN')
            ORDER BY table_schema, table_name
            """,
            (list(allowed),),
        ).fetchall()

        discovered = []
        for schema_name, table_name, table_type in tables:
            if table_name not in allowed.get(schema_name, []):
                continue
            columns = connection.execute(
                """
                SELECT c.column_name, c.data_type, c.udt_name, c.is_nullable,
                       c.column_default,
                       col_description(
                           (quote_ident(c.table_schema) || '.' || quote_ident(c.table_name))::regclass,
                           c.ordinal_position
                       ) AS column_comment
                FROM information_schema.columns AS c
                WHERE c.table_schema = %s AND c.table_name = %s
                ORDER BY c.ordinal_position
                """,
                (schema_name, table_name),
            ).fetchall()
            constraints = connection.execute(
                """
                SELECT con.conname, con.contype, pg_get_constraintdef(con.oid, true)
                FROM pg_catalog.pg_constraint AS con
                JOIN pg_catalog.pg_class AS rel ON rel.oid = con.conrelid
                JOIN pg_catalog.pg_namespace AS ns ON ns.oid = rel.relnamespace
                WHERE ns.nspname = %s AND rel.relname = %s
                  AND con.contype IN ('p', 'u', 'f', 'c')
                  AND (con.contype <> 'f' OR EXISTS (
                      SELECT 1
                      FROM pg_catalog.pg_class AS target_rel
                      JOIN pg_catalog.pg_namespace AS target_ns ON target_ns.oid = target_rel.relnamespace
                      WHERE target_rel.oid = con.confrelid
                        AND target_ns.nspname || '.' || target_rel.relname = ANY(%s)
                  ))
                ORDER BY con.contype, con.conname
                """,
                (schema_name, table_name, [f"{s}.{t}" for s, names in approved_tables().items() for t in names]),
            ).fetchall()
            table_comment = connection.execute(
                """
                SELECT obj_description(c.oid, 'pg_class')
                FROM pg_catalog.pg_class AS c
                JOIN pg_catalog.pg_namespace AS ns ON ns.oid = c.relnamespace
                WHERE ns.nspname = %s AND c.relname = %s
                """,
                (schema_name, table_name),
            ).fetchone()
            discovered.append({
                "schema": schema_name,
                "table": table_name,
                "table_type": table_type,
                "comment": table_comment[0] if table_comment else None,
                "columns": [
                    {
                        "name": row[0], "data_type": row[1], "database_type": row[2],
                        "nullable": row[3] == "YES", "default": row[4], "comment": row[5],
                    }
                    for row in columns
                ],
                "constraints": [
                    {"name": row[0], "type": {"p": "primary_key", "u": "unique", "f": "foreign_key", "c": "check"}.get(row[1], row[1]), "definition": row[2]}
                    for row in constraints
                ],
            })

    return {
        "database": identity[0],
        "database_role": identity[1],
        "transaction_read_only": identity[2] == "on",
        "approved_schemas": approved_schemas,
        "domain": domain,
        "missing_schemas": sorted(set(approved_schemas) - existing_schemas),
        "tables": discovered,
        "table_count": len(discovered),
        "warning": "Metadata inventory only. This endpoint does not read business rows or enable SQL execution.",
    }
