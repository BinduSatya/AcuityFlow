"""Short-term event storage and retrieval backed by Amazon Bedrock AgentCore Memory."""
from datetime import datetime, timezone
import hashlib
from typing import Any

from schemas.conversation_input import ConversationMessage

from memory.agentcore_client import get_data_client, get_memory_id


def _event_token(actor_id: str, session_id: str, request_id: str, role: str) -> str:
    raw = f"{actor_id}:{session_id}:{request_id}:{role}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _save_message(actor_id: str, session_id: str, request_id: str, role: str, content: str) -> dict[str, Any]:
    response = get_data_client().create_event(
        memoryId=get_memory_id(),
        actorId=actor_id,
        sessionId=session_id,
        eventTimestamp=datetime.now(timezone.utc),
        clientToken=_event_token(actor_id, session_id, request_id, role),
        payload=[{
            "conversational": {
                "content": {"text": content},
                "role": role.upper(),
            }
        }],
    )
    return response["event"]


def save_user_message(actor_id: str, session_id: str, request_id: str, content: str) -> dict[str, Any]:
    return _save_message(actor_id, session_id, request_id, "USER", content)


def save_assistant_message(actor_id: str, session_id: str, request_id: str, content: str) -> dict[str, Any]:
    return _save_message(actor_id, session_id, request_id, "ASSISTANT", content)


def get_conversation_history(actor_id: str, session_id: str, limit: int = 200) -> list[ConversationMessage]:
    client = get_data_client()
    events: list[dict[str, Any]] = []
    next_token = None
    while len(events) < limit:
        args: dict[str, Any] = {
            "memoryId": get_memory_id(),
            "actorId": actor_id,
            "sessionId": session_id,
            "includePayloads": True,
            "maxResults": min(100, limit - len(events)),
        }
        if next_token:
            args["nextToken"] = next_token
        response = client.list_events(**args)
        page = response.get("events", [])
        if not page:
            break
        events.extend(page)
        next_token = response.get("nextToken")
        if not next_token:
            break

    chronological = sorted(events, key=lambda event: event.get("eventTimestamp") or datetime.min.replace(tzinfo=timezone.utc))
    messages: list[ConversationMessage] = []
    for event in chronological:
        for item in event.get("payload", []):
            conversational = item.get("conversational")
            if not conversational:
                continue
            role = str(conversational.get("role", "")).casefold()
            text = conversational.get("content", {}).get("text")
            if role in {"user", "assistant"} and isinstance(text, str) and text:
                messages.append(ConversationMessage(role=role, content=text))
    return messages[-limit:]


def get_relevant_context(actor_id: str, session_id: str, limit: int = 20) -> list[ConversationMessage]:
    """Initial 4B context window: the newest 20 messages; semantic relevance is 4C scope."""
    return get_conversation_history(actor_id, session_id, limit=limit)
