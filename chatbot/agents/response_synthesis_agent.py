"""Agent 5's 5A/5B quality gate; deterministic until synthesis blocks are built."""
from schemas.agent5 import Agent5Result, SpecialistOutput, SourceReference
from services.response.authority import evidence_authority


def finalize_response(outputs: list[SpecialistOutput], *, fallback: str = "") -> Agent5Result:
    """Render only backend-normalized specialist outputs using source authority rules.

    5A/5B deliberately make no LLM call. Conflict and semantic validation belong to
    later Agent 5 blocks; this gate keeps current evidence and partial failures visible.
    """
    evidence_authority()
    if not outputs:
        return Agent5Result(status="unavailable", response=fallback or "No specialist result is available.")
    parts = []
    sources: dict[str, SourceReference] = {}
    missing = []
    for output in outputs:
        if output.agent == "knowledge_agent" and output.sources:
            refs = []
            for source in output.sources:
                sources[source.source_id] = source
                label = (f"{source.ticket_key} [{source.source_id}]"
                         if source.ticket_key and source.ticket_key != source.source_id
                         else source.source_id)
                refs.append(f"{label} ({source.source_url})" if source.source_url else label)
            text = output.response + "\n\nSources: " + ", ".join(dict.fromkeys(refs))
        else:
            text = output.response
        if text:
            parts.append(text)
        missing.extend(output.missing_information)
    statuses = {output.status for output in outputs}
    status = "success" if statuses == {"success"} else "partial_success" if "success" in statuses or "partial_success" in statuses else "unavailable"
    return Agent5Result(status=status, response="\n\n".join(parts) or fallback or "No verified response is available.",
                        sources=list(sources.values()), missing_information=list(dict.fromkeys(missing)))
