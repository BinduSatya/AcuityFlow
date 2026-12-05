"""Common contracts for the Agent 5 response layer."""
from typing import Any, Literal

from pydantic import BaseModel, Field


class SourceReference(BaseModel):
    source_id: str
    ticket_key: str | None = None
    source_url: str | None = None
    project_id: str | None = None


class GroundedFinding(BaseModel):
    finding_id: str
    claim: str
    source_ids: list[str] = Field(default_factory=list)


class QueryEvidence(BaseModel):
    evidence_id: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    may_be_truncated: bool = False


class SpecialistOutput(BaseModel):
    agent: Literal["knowledge_agent", "analytics_agent", "conversation_agent"]
    status: Literal["success", "partial_success", "unavailable", "error"]
    response: str
    source_type: str
    scope_project_ids: list[str] = Field(default_factory=list)
    findings: list[GroundedFinding] = Field(default_factory=list)
    sources: list[SourceReference] = Field(default_factory=list)
    queries: list[QueryEvidence] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)


class Agent5Result(BaseModel):
    agent: Literal["response_synthesis_agent"] = "response_synthesis_agent"
    status: Literal["success", "partial_success", "unavailable"]
    response: str
    sources: list[SourceReference] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    llm_invoked: bool = False
