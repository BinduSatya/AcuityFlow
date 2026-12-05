from pydantic import BaseModel, Field

from schemas.routing_output import RoutingPlan


class Agent1ChatTurnResponse(BaseModel):
    conversation_id: str
    request_id: str
    response: str
    response_type: str
    route: RoutingPlan
    agents_used: list[str] = Field(default_factory=list)
    agent3_selection: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
