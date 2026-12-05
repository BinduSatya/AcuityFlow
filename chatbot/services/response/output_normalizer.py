"""Adapt real Agent 2/3/4 return values to one Agent 5 contract."""
from typing import Any

from schemas.agent5 import GroundedFinding, QueryEvidence, SourceReference, SpecialistOutput
from services.knowledge_context import authorized_project
from services.response.authority import evidence_authority


def _strings(values: Any) -> list[str]:
    return [str(value) for value in (values or []) if isinstance(value, str) and value.strip()]


def normalize_knowledge_output(result: dict, *, actor_id: str) -> SpecialistOutput:
    rules = evidence_authority()
    project_id = result.get("project_id")
    if project_id:
        authorized_project(actor_id, project_id)
    mode = result.get("retrieval_mode")
    source_type = {"bedrock_knowledge_base": "knowledge_base",
                   "local_fixture": "canonical_ticket_record"}.get(mode, "unavailable")
    allowed_sources = {rules["ticket_description"].primary_source,
                       rules["ticket_description"].fallback}
    sources = []
    if source_type in allowed_sources:
        for source in result.get("sources") or []:
            source_id = source.get("document_id")
            if not isinstance(source_id, str) or not source_id:
                continue
            source_project = source.get("project_id") or project_id
            if source_project and project_id and source_project != project_id:
                continue
            url = source.get("source_url")
            sources.append(SourceReference(
                source_id=source_id,
                ticket_key=source.get("external_key"),
                source_url=url if isinstance(url, str) and url.startswith("https://") else None,
                project_id=source_project,
            ))
    valid_ids = {source.source_id for source in sources}
    findings = []
    for index, finding in enumerate(result.get("findings") or [], 1):
        claim = finding.get("claim") if isinstance(finding, dict) else getattr(finding, "claim", None)
        ids = finding.get("source_ids") if isinstance(finding, dict) else getattr(finding, "source_ids", None)
        cited = [source_id for source_id in _strings(ids) if source_id in valid_ids]
        if isinstance(claim, str) and claim.strip() and cited:
            findings.append(GroundedFinding(finding_id=f"K{index}", claim=claim, source_ids=cited))
    missing = _strings(result.get("missing_information"))
    response = str(result.get("answer") or "").strip()
    status = "error" if not response else "partial_success" if missing else "success"
    return SpecialistOutput(agent="knowledge_agent", status=status, response=response,
                            source_type=source_type,
                            scope_project_ids=[project_id] if project_id else [],
                            findings=findings, sources=sources, missing_information=missing)


def normalize_analytics_output(result: dict) -> SpecialistOutput:
    rules = evidence_authority()
    assert rules["ticket_count"].primary_source == "postgresql"
    queries = []
    invalid_evidence = False
    for item in result.get("evidence") or []:
        if not isinstance(item, dict) or not all(key in item for key in ("id", "sql", "columns", "rows")):
            invalid_evidence = True
            continue
        queries.append(QueryEvidence(evidence_id=item["id"], sql=item["sql"],
                                     columns=item["columns"], rows=item["rows"],
                                     may_be_truncated=bool(item.get("may_be_truncated", False))))
    missing = _strings(result.get("missing_information"))
    response = str(result.get("response") or "").strip()
    if invalid_evidence or (result.get("executed") is True and not queries):
        return SpecialistOutput(agent="analytics_agent", status="unavailable", response="The analytics result lacked auditable PostgreSQL evidence.",
                                source_type="postgresql", missing_information=["Auditable query rows"])
    status = "error" if not response else "partial_success" if missing else "success"
    return SpecialistOutput(agent="analytics_agent", status=status, response=response,
                            source_type="postgresql", queries=queries, missing_information=missing)


def normalize_conversation_output(result: Any) -> SpecialistOutput:
    return SpecialistOutput(agent="conversation_agent", status="success",
                            response=str(result.response).strip(), source_type="conversation",
                            missing_information=_strings(getattr(result, "missing_information", [])))


def normalize_error(agent: str, message: str) -> SpecialistOutput:
    return SpecialistOutput(agent=agent, status="error", response=message,
                            source_type="unavailable", missing_information=[message])


def normalize_agent_outputs(raw: list[tuple[str, Any]], *, actor_id: str) -> list[SpecialistOutput]:
    adapters = {
        "knowledge_agent": lambda value: normalize_knowledge_output(value, actor_id=actor_id),
        "analytics_agent": normalize_analytics_output,
        "conversation_agent": normalize_conversation_output,
    }
    return [adapters[name](value) for name, value in raw]
