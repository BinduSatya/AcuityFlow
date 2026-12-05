"""Fail-closed PostgreSQL SELECT subset, with an explicit AST allowlist."""
import json
from pathlib import Path
import sqlglot
from sqlglot import exp

POLICY = Path(__file__).resolve().parents[2] / "config" / "analytics_query_tables.json"
NODES = set("Select From Table Identifier TableAlias Column Alias Literal Star Count Sum Avg Min Max Distinct Where Group Having Order Ordered Limit Join EQ NEQ GT GTE LT LTE And Or Not Is Null Boolean In Between Paren Add Sub Mul Div Neg Case If Coalesce".split())


def validate_sql(statement: str) -> dict:
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 16000:
        raise ValueError("SQL must contain 1 to 16000 characters.")
    try:
        parsed = sqlglot.parse(statement, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise ValueError("Invalid PostgreSQL syntax.") from exc
    if len(parsed) != 1 or not isinstance(parsed[0], exp.Select):
        raise ValueError("Exactly one SELECT is required.")
    tree = parsed[0]
    nodes = list(tree.walk())
    if len(nodes) > 250 or any(type(node).__name__ not in NODES for node in nodes):
        raise ValueError("Unsupported or unsafe SQL construct.")
    policy = json.loads(POLICY.read_text())
    tables = list(tree.find_all(exp.Table))
    if not 1 <= len(tables) <= 4:
        raise ValueError("A query must use 1 to 4 approved tables.")
    aliases = {}
    for table in tables:
        name = f"{table.db}.{table.name}"
        if table.catalog or name not in policy or table.alias_or_name in aliases:
            raise ValueError("Table or alias is not approved.")
        aliases[table.alias_or_name] = policy[name]
    for column in tree.find_all(exp.Column):
        if column.catalog or column.db:
            raise ValueError("Use table aliases for column references.")
        candidates = [aliases[column.table]] if column.table in aliases else ([] if column.table else list(aliases.values()))
        if sum(column.name in columns for columns in candidates) != 1:
            raise ValueError("Unknown, ambiguous, or restricted column.")
    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count):
            raise ValueError("Only COUNT(*) may use a wildcard.")
    for join in tree.find_all(exp.Join):
        if not join.args.get("on") or join.args.get("kind") == "CROSS":
            raise ValueError("Joins require an explicit ON condition.")
    limit = tree.args.get("limit")
    if limit:
        value = limit.expression
        if not isinstance(value, exp.Literal) or not value.is_int or not 0 <= int(value.this) <= 200:
            raise ValueError("LIMIT must be an integer between 0 and 200.")
    else:
        tree = tree.limit(200)
    return {"valid": True, "sql": tree.sql(dialect="postgres"), "tables": sorted(f"{t.db}.{t.name}" for t in tables), "row_limit": 200}
