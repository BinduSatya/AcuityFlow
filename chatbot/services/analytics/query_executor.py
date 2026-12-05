"""Bounded execution with server-supplied identity and database-enforced scope."""
import json
import time
from uuid import UUID
import psycopg
from config import _setting
from services.analytics.sql_validator import validate_sql

MAX_ESTIMATED_COST = 100000


def execute_readonly_query(statement: str, *, actor_id: str, organisation_id: str) -> dict:
    actor = str(UUID(actor_id))
    if organisation_id != "org-phase2-demo":
        raise ValueError("Organisation is not supported by this deployment.")
    checked = validate_sql(statement)
    dsn = _setting("ANALYTICS_QUERY_DATABASE_URL", "")
    if not dsn:
        raise RuntimeError("Restricted query connection is not configured.")
    started = time.monotonic()
    try:
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout='3s'")
            conn.execute("SET LOCAL lock_timeout='1s'")
            identity = conn.execute("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()
            if not identity or identity[0] != "acuityflow_query" or identity[1] or identity[2]:
                raise RuntimeError("Query connection must use the restricted query role.")
            conn.execute("SELECT set_config('acuityflow.actor', %s, true), set_config('acuityflow.organisation', %s, true)", (actor, organisation_id))
            plan = conn.execute("EXPLAIN (FORMAT JSON) " + checked["sql"]).fetchone()[0][0]["Plan"]
            def max_cost(node):
                return max([node.get("Total Cost", 0)] + [max_cost(child) for child in node.get("Plans", [])])
            if max_cost(plan) > MAX_ESTIMATED_COST:
                raise ValueError("Estimated query cost exceeds the limit.")
            with conn.cursor(name="analytics_result") as cursor:
                cursor.execute(checked["sql"])
                rows = cursor.fetchmany(201)
                columns = [column.name for column in cursor.description]
                encoded = json.dumps(rows, default=str).encode()
                if len(rows) > 200 or len(encoded) > 262144:
                    raise ValueError("Query result exceeds row or payload limit.")
            conn.rollback()
        return {"columns": columns, "rows": json.loads(encoded), "row_count": len(rows),
                "row_limit": 200, "may_be_truncated": len(rows) == 200,
                "elapsed_ms": round((time.monotonic()-started)*1000), "read_only": True}
    except psycopg.Error as exc:
        raise ValueError(f"Database rejected query (SQLSTATE {exc.sqlstate or 'unknown'}).") from None
