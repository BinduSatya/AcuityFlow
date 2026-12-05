"""Inspect the Phase 2 seed used by the existing profile picker.

Relationships and types here are observations of seed rows, not PostgreSQL DDL.
"""
from collections import defaultdict
from datetime import datetime
from typing import Any

from services.demo_identity import phase2_tables


RESTRICTED = {
    "integration.connections", "integration.external_identities",
    "integration.external_records", "ops.history",
}
SENSITIVE_NAMES = ("password", "secret", "token", "credential", "payload", "raw_")


def _value_type(value: Any) -> str:
    if value is None:
        return "unknown"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, (dict, list)):
        return "json"
    if isinstance(value, str):
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            return "datetime"
        except ValueError:
            return "text"
    return type(value).__name__


def discover_seed_schema() -> dict[str, Any]:
    tables = phase2_tables()
    id_owners: dict[str, set[str]] = defaultdict(set)
    for name, rows in tables.items():
        for row in rows:
            if row.get("id") is not None:
                id_owners[str(row["id"])].add(name)

    discovered = []
    for qualified_name, rows in sorted(tables.items()):
        schema, table = qualified_name.split(".", 1)
        keys = sorted({key for row in rows for key in row})
        columns = []
        relationships = []
        for key in keys:
            values = [row.get(key) for row in rows]
            types = sorted({_value_type(value) for value in values if value is not None})
            sensitive = any(part in key.casefold() for part in SENSITIVE_NAMES)
            columns.append({
                "name": key, "data_type": ", ".join(types) or "unknown",
                "database_type": "seed observation", "nullable": any(value is None for value in values),
                "default": None, "comment": "Restricted field" if sensitive else None,
                "restricted": sensitive,
            })
            if key.endswith("_id") and key != "id":
                targets = {
                    owner for value in values if value is not None
                    for owner in id_owners.get(str(value), set()) if owner != qualified_name
                }
                if len(targets) == 1:
                    relationships.append({"column": key, "target": next(iter(targets)), "basis": "matching seed IDs"})
        ids = [str(row["id"]) for row in rows if row.get("id") is not None]
        unique_id = bool(rows) and len(ids) == len(rows) and len(set(ids)) == len(ids)
        discovered.append({
            "schema": schema, "table": table, "table_type": "SEED TABLE", "row_count": len(rows),
            "access": "restricted" if qualified_name in RESTRICTED else "catalogue only",
            "comment": "Observed Phase 2 seed structure; not a physical PostgreSQL schema.",
            "columns": columns,
            "constraints": ([{"name": "observed_unique_id", "type": "observed_unique", "definition": "id is unique in supplied rows"}] if unique_id else [])
            + [{"name": f"observed_{r['column']}", "type": "observed_relationship",
                "definition": f"{r['column']} -> {r['target']} ({r['basis']})"} for r in relationships],
        })
    return {
        "database": "Phase 2 local seed", "database_role": "local file reader",
        "source": "phase2_seed",
        "transaction_read_only": True, "approved_schemas": sorted({t["schema"] for t in discovered}),
        "missing_schemas": [], "tables": discovered, "table_count": len(discovered),
        "warning": "Types and relationships are inferred from supplied rows. No SQL or business records are exposed by this endpoint.",
    }
