"""Load the application-owned capability registry."""
import json
from functools import lru_cache
from pathlib import Path
from typing import Any


REGISTRY_PATH = Path(__file__).resolve().parents[1] / "config" / "application_capabilities.json"


@lru_cache
def get_capability_registry() -> dict[str, Any]:
    with REGISTRY_PATH.open(encoding="utf-8") as handle:
        registry = json.load(handle)
    capabilities = registry.get("capabilities")
    if not isinstance(capabilities, list) or not capabilities:
        raise ValueError("Capability registry must contain a non-empty capabilities list.")
    ids = [item.get("id") for item in capabilities]
    if any(not capability_id for capability_id in ids) or len(ids) != len(set(ids)):
        raise ValueError("Capability IDs must be present and unique.")
    return registry


def capability_context() -> dict[str, Any]:
    """Return enabled and disabled entries so Agent 4 can explain limits accurately."""
    registry = get_capability_registry()
    return {
        "application_name": registry["application_name"],
        "available_capabilities": [item for item in registry["capabilities"] if item["enabled"]],
        "unavailable_capabilities": [item for item in registry["capabilities"] if not item["enabled"]],
    }
