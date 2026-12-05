"""Check 3B endpoints independently with the Agents FastAPI app."""
from fastapi.testclient import TestClient

from main import app


with TestClient(app) as client:
    assert client.get("/api/agent3/catalog/domains").status_code == 401
    assert client.post("/api/demo/login", json={"user_id": "507e3b7e-1c51-5467-bddf-cb7f53d811cf"}).status_code == 200
    domains = client.get("/api/agent3/catalog/domains")
    assert domains.status_code == 200, domains.text
    assert {item["id"] for item in domains.json()["domains"]} == {"delivery", "workforce"}
    table = client.get("/api/agent3/catalog/tables/work/sprint_items")
    assert table.status_code == 200 and table.json()["grain"]
    metric = client.get("/api/agent3/catalog/metrics/sprint_completion_percentage")
    assert metric.status_code == 200 and metric.json()["status"] == "not_defined"
    assert metric.json()["formula"] is None
    relationships = client.get("/api/agent3/catalog/relationships/work/sprint_items")
    assert relationships.status_code == 200 and relationships.json()["relationships"]
    search = client.get("/api/agent3/catalog/search", params={"q": "sprint membership"})
    assert search.status_code == 200 and search.json()["results"]
    assert client.get("/api/agent3/catalog/tables/ops/history").status_code == 404
    validation = client.get("/api/agent3/catalog/validate")
    assert validation.status_code == 200 and validation.json()["valid"], validation.text
    client.post("/api/demo/logout")
    assert client.post("/api/demo/login", json={"user_id": "c23cca9d-91a2-5c27-8f35-7f0efa019139"}).status_code == 200
    assert client.get("/api/agent3/catalog/domains").status_code == 403
print("3B API: PASS (catalog lookup, undefined metric, live validation, scope, admin access)")
