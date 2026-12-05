"""Application-owned source authority for Agent 5."""
import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict


AUTHORITY_PATH = Path(__file__).resolve().parents[2] / "config" / "evidence_authority.json"


class AuthorityRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    primary_source: str
    fallback: str | None = None
    available: bool = True
    allow_inference: bool = False
    requires_defined_metric: bool = False


# These safety properties cannot be weakened by editing the JSON file alone.
CRITICAL_PRIMARY = {
    "ticket_count": "postgresql",
    "current_ticket_status": "postgresql",
    "current_employee_assignments": "postgresql",
    "sprint_membership": "postgresql",
    "effort_allocation": "postgresql",
    "historical_status": "postgresql_history",
    "blocker_explanation": "documented_evidence",
    "employee_identity": "demo_session",
    "previous_conversation": "agentcore_memory",
    "application_capabilities": "capability_registry",
    "access_permissions": "authorization_service",
    "metric_definitions": "semantic_catalog",
}


@lru_cache
def evidence_authority() -> dict[str, AuthorityRule]:
    raw = json.loads(AUTHORITY_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Evidence authority must be an object.")
    rules = {name: AuthorityRule.model_validate(value) for name, value in raw.items()}
    for name, source in CRITICAL_PRIMARY.items():
        rule = rules.get(name)
        if rule is None or rule.primary_source != source or rule.fallback is not None:
            raise ValueError(f"Critical evidence authority for {name} must be {source} without fallback.")
    if rules["blocker_explanation"].allow_inference:
        raise ValueError("Blocker explanations must not permit unsupported inference.")
    if rules["historical_status"].available or not rules["effort_allocation"].requires_defined_metric:
        raise ValueError("Unverified historical and effort metrics must remain unavailable without definition.")
    description = rules.get("ticket_description")
    if not description or description.primary_source != "knowledge_base" or description.fallback != "canonical_ticket_record":
        raise ValueError("Ticket descriptions must use the Knowledge Base or canonical ticket record.")
    return rules
