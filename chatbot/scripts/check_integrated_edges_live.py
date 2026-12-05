"""Live mixed-agent and project-isolation checks through Agent 1."""
import json
from uuid import uuid4
from fastapi.testclient import TestClient
from main import app
from services.knowledge_context import dataset
from services.demo_identity import get_demo_profile

data=dataset()
projects=data["projects"]
with TestClient(app) as client:
    client.post("/api/demo/login",json={"user_id":"507e3b7e-1c51-5467-bddf-cb7f53d811cf"}).raise_for_status()
    chat=client.post("/api/agent1/conversations").json()["conversation_id"]
    q=f"For {projects[1]['name']}, how many tickets are currently done, and explain the requirements of GRR-12 with a source?"
    answer=client.post(f"/api/agent1/conversations/{chat}/messages",json={"query":q,"request_id":str(uuid4())})
    answer.raise_for_status()
    mixed=answer.json()
    print(json.dumps({"case":"mixed","agents_used":mixed["agents_used"],"response":mixed["response"]}),flush=True)
    assert {"knowledge_agent","analytics_agent"} <= set(mixed["agents_used"])
    assert "Sources:" in mixed["response"] and "query-" in mixed["response"]
    # Find a currently single-project user, then ask for the other project's data.
    from datetime import datetime, timezone
    from services.demo_identity import _effective
    memberships={}
    for row in json.loads(open("data_seed_bundle/data/phase2_rows.json",encoding="utf-8").read())["tables"]["people.memberships"]:
        if row.get("project_id") and _effective(row,datetime.now(timezone.utc)):
            memberships.setdefault(row["user_id"],set()).add(row["project_id"])
    actor,access=next((uid,ids) for uid,ids in memberships.items() if len(ids)==1 and get_demo_profile(uid) and get_demo_profile(uid)["app_role"] != "ADMIN")
    denied=next(project for project in projects if project["id"] not in access)
    client.post("/api/demo/login",json={"user_id":actor}).raise_for_status()
    chat=client.post("/api/agent1/conversations").json()["conversation_id"]
    q=f"How many tickets are in {denied['name']}? Explain its tickets too."
    answer=client.post(f"/api/agent1/conversations/{chat}/messages",json={"query":q,"request_id":str(uuid4())})
    answer.raise_for_status()
    limited=answer.json()
    print(json.dumps({"case":"unauthorized_project","agents_used":limited["agents_used"],"response":limited["response"]}),flush=True)
    assert "authorized" in limited["response"].lower() or "permission" in limited["response"].lower() or "access" in limited["response"].lower()
print("Integrated edge checks passed.")
