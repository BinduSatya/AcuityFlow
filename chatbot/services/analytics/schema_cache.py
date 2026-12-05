"""Bounded-lifetime technical metadata cache; refresh after migrations."""
from copy import deepcopy
from threading import RLock
from time import monotonic
from services.analytics.schema_discovery import discover_schema, approved_tables

_lock = RLock()
_snapshot = None
_expires = 0.0
_policy = None


def schema_snapshot(refresh: bool = False) -> dict:
    global _snapshot, _expires, _policy
    policy = repr(approved_tables())
    with _lock:
        if refresh or _snapshot is None or monotonic() >= _expires or policy != _policy:
            _snapshot = discover_schema()
            _expires = monotonic() + 60
            _policy = policy
        return deepcopy(_snapshot)


def inspect_table(name: str) -> dict:
    for table in schema_snapshot()["tables"]:
        if f"{table['schema']}.{table['table']}" == name:
            return table
    raise ValueError("Table is not available in approved metadata.")
