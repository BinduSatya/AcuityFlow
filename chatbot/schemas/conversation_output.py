from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ConversationOutput(BaseModel):
    response_type: str = Field(description="Short category such as greeting, capability_inquiry, domain_explanation, response_transformation, reroute_required, or unsupported_request")
    response: str = Field(description="Natural language response to the user")
    requires_rerouting: bool = Field(description="True when fresh project or ticket data must be retrieved by another agent")
    suggested_agent: Literal["analytics_agent", "knowledge_agent"] | None = Field(
        default=None, description="Specialist that should handle fresh business data, when rerouting is needed"
    )
    missing_information: list[str] = Field(default_factory=list)

    @field_validator("missing_information", mode="before")
    @classmethod
    def null_to_empty(cls, value: object) -> object:
        return [] if value is None else value


class ConversationResponse(ConversationOutput):
    request_id: str
    agent: Literal["conversation_agent"] = "conversation_agent"
    status: Literal["success"] = "success"


class ConversationTurnResponse(ConversationResponse):
    conversation_id: str
