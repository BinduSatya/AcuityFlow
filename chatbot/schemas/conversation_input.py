from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class UserContext(BaseModel):
    employee_id: str | None = None
    display_name: str | None = None
    role: str | None = None
    designation: str | None = None
    department: list[str] = Field(default_factory=list)
    teams: list[str] = Field(default_factory=list)
    project_memberships: list[dict[str, str]] = Field(default_factory=list)


class CapabilityDefinition(BaseModel):
    id: str
    description: str
    agent: str | None = None
    enabled: bool


class ConversationRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: f"req-{uuid4()}", max_length=100)
    query: str = Field(min_length=1, max_length=4000)
    intent: str = Field(default="auto", max_length=100)
    user_context: UserContext | None = None
    conversation_context: list[ConversationMessage] = Field(default_factory=list, max_length=20)
    conversation_state: dict = Field(default_factory=dict)


class ConversationTurnRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: f"req-{uuid4()}", max_length=100)
    query: str = Field(min_length=1, max_length=4000)
    intent: str = Field(default="auto", max_length=100)


class ConversationAgentInput(BaseModel):
    request_id: str
    query: str
    intent: str
    user_context: UserContext | None = None
    conversation_context: list[ConversationMessage] = Field(default_factory=list)
    conversation_state: dict = Field(default_factory=dict)
    application_name: str
    available_capabilities: list[CapabilityDefinition] = Field(default_factory=list)
    unavailable_capabilities: list[CapabilityDefinition] = Field(default_factory=list)
