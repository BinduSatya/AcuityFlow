"""Live Agent 1 check for unsupported people relationships and specialist handoff."""
import json
from uuid import uuid4

from fastapi.testclient import TestClient

from main import app
from memory.context_manager import empty_state
from memory.session_manager import save_conversation_state


with TestClient(app) as client:
    client.post(
        "/api/demo/login",
        json={"user_id": "507e3b7e-1c51-5467-bddf-cb7f53d811cf"},
    ).raise_for_status()
    for question in (
        "How many employees work under me?",
        "Who is working under me?",
        "How many tickets can I access in total?",
    ):
        conversation = client.post("/api/agent1/conversations").json()["conversation_id"]
        if question == "How many employees work under me?":
            old_state = empty_state()
            old_state["active_context"]["intent"] = "sprint_analytics"
            save_conversation_state(
                "org-phase2-demo-user-507e3b7e-1c51-5467-bddf-cb7f53d811cf",
                conversation, old_state,
            )
        response = client.post(
            f"/api/agent1/conversations/{conversation}/messages",
            json={"query": question, "request_id": str(uuid4())},
        )
        response.raise_for_status()
        result = response.json()
        print(json.dumps({"question": question, "route": result["route"]["required_agents"],
                          "agents_used": result["agents_used"], "answer": result["response"]}),
              flush=True)
        assert "analytics_agent" in result["agents_used"]
        assert "contact agent" not in result["response"].lower()
        if "under me" in question:
            assert "relationship" in result["response"].lower() or "report" in result["response"].lower()
            assert any(phrase in result["response"].lower() for phrase in
                       ("not recorded", "no direct", "does not record"))
        else:
            assert "89" in result["response"]
print("People-routing live checks passed.", flush=True)
