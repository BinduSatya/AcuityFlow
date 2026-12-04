from datetime import UTC, datetime
from uuid import uuid4


def append_audit(
    tables: dict,
    organisation_id: str,
    actor_id: str,
    action: str,
    entity_type: str,
    entity_id: str,
    before: dict | None = None,
    after: dict | None = None,
    reason: str = "",
    occurred_at: datetime | None = None,
) -> dict:
    row = {
        "id": str(uuid4()),
        "organisation_id": organisation_id,
        "actor_id": actor_id,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "before": before,
        "after": after,
        "occurred_at": (occurred_at or datetime.now(UTC)).isoformat(),
        "correlation_id": str(uuid4()),
        "reason": reason,
    }
    tables["audit_events"].append(row)
    return row
