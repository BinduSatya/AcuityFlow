from typing import Literal

from pydantic import BaseModel, Field, field_validator


AgentName = Literal["analytics_agent", "knowledge_agent", "conversation_agent"]


class RoutingPlan(BaseModel):
    intent: str = Field(description="Short label for the user's intent")
    summary: str = Field(description="One sentence explaining what the user wants")
    entities: dict[str, list[str] | str | None] = Field(
        description="Entities explicitly mentioned, such as people, projects, tickets, sprints, dates, and metrics"
    )
    required_agents: list[AgentName] = Field(
        description="Specialist agents needed for the next step; use an empty list for simple conversation"
    )
    execution_mode: Literal["single", "parallel", "clarification"]
    requires_entity_resolution: bool
    clarification_questions: list[str] = Field(default_factory=list)
    rationale: str = Field(description="Brief explanation of the routing decision")

    @field_validator("clarification_questions", mode="before")
    @classmethod
    def normalize_missing_questions(cls, value: object) -> object:
        # Models sometimes emit explicit null despite the JSON schema describing an array.
        return [] if value is None else value
