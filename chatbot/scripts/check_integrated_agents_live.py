"""Live checks: real Bedrock routing, specialist calls, PostgreSQL and KB retrieval."""
import json
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from main import app

queries = [
    "How many tickets can I access in total? Use the current database.",
    "How many of those are currently done?",
    "Explain the requirements of GRR-12 and cite the evidence.",
    "What can you help me with?",
    "What was the exact historical sprint completion percentage at sprint close?",
]
results=[]
with TestClient(app) as client:
    client.post("/api/demo/login",json={"user_id":"507e3b7e-1c51-5467-bddf-cb7f53d811cf"}).raise_for_status()
    conversation=client.post("/api/agent1/conversations").json()["conversation_id"]
    for query in queries:
        response=client.post(f"/api/agent1/conversations/{conversation}/messages",json={"query":query,"request_id":str(uuid4())})
        response.raise_for_status()
        payload=response.json()
        record={"query":query,"agents_used":payload["agents_used"],"response":payload["response"],"response_type":payload["response_type"]}
        results.append(record)
        print(json.dumps(record),flush=True)
path=Path(__file__).resolve().parents[1]/"instance/integrated-agent-live-results.json"
path.write_text(json.dumps(results,indent=2))
assert "analytics_agent" in results[0]["agents_used"] and "89" in results[0]["response"], "Total count failed"
assert "analytics_agent" in results[1]["agents_used"], "Analytics follow-up failed"
assert "knowledge_agent" in results[2]["agents_used"] and "Sources:" in results[2]["response"], "Grounded knowledge failed"
assert "conversation_agent" in results[3]["agents_used"], "Capability routing failed"
print("Integrated live smoke checks passed.",flush=True)
