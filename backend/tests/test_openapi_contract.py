from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from app.api_contract import WRITE_SESSION
from app.config import Settings
from app.main import create_app
from app.response_models import RESPONSES
from tests.test_core import SEED, authenticate


def test_every_success_response_has_a_shape_and_references_resolve():
    schema = create_app().openapi()
    for methods in schema["paths"].values():
        for operation in methods.values():
            success = [
                value for code, value in operation["responses"].items() if code.startswith("2")
            ]
            for value in success:
                if operation["operationId"].startswith("logout_"):
                    assert "content" not in value
                else:
                    assert value["content"]
                    for media in value["content"].values():
                        assert media["schema"], operation["operationId"]

    def check_references(node):
        if isinstance(node, list):
            for item in node:
                check_references(item)
        if isinstance(node, dict):
            if "$ref" in node:
                target = schema
                for key in node["$ref"].removeprefix("#/").split("/"):
                    target = target[key]
            for item in node.values():
                check_references(item)

    check_references(schema)


def test_security_validation_and_file_contracts():
    schema = create_app().openapi()
    paths = schema["paths"]
    schemes = schema["components"]["securitySchemes"]
    assert schemes["SessionCookie"]["name"] == "af_session"
    assert schemes["CsrfHeader"]["name"] == "X-CSRF-Token"
    assert paths["/api/v1/auth/login"]["post"]["security"] == []
    assert paths["/api/v1/me"]["get"]["security"] == [{"SessionCookie": []}]
    assert paths["/api/v1/tickets"]["post"]["security"] == [WRITE_SESSION]
    assert paths["/api/v1/auth/signup"]["post"]["security"] == [{}, WRITE_SESSION]
    create = paths["/api/v1/tickets"]["post"]
    assert create["responses"]["201"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/TicketView"
    }
    errors = create["responses"]["422"]["content"]["application/json"]["schema"]["anyOf"]
    assert {item["$ref"].split("/")[-1] for item in errors} == {
        "DomainError",
        "HTTPValidationError",
    }
    webhook = paths["/api/v1/integrations/{connection_id}/webhook"]["post"]
    assert webhook["security"] == [{"GitHubSignature": []}]
    assert schemes["GitHubSignature"]["name"] == "X-Hub-Signature-256"
    assert any(p["name"] == "X-GitHub-Delivery" and p["required"] for p in webhook["parameters"])
    assert webhook["requestBody"]["required"]
    download = paths["/api/v1/exports/{export_id}/download"]["get"]["responses"]["200"]["content"]
    assert "application/json" not in download
    assert len(download) == 3
    assert all(media["schema"]["format"] == "binary" for media in download.values())
    upload = paths["/api/v1/review-forms/{form_id}/attachments"]["post"]["requestBody"]
    assert set(upload["content"]) == {"image/png", "image/jpeg"}


def test_read_projections_match_the_documented_dtos(tmp_path):
    settings = Settings(
        seed_file=SEED, runtime_file=tmp_path / "state.json", demo_password="synthetic-password-123"
    )
    with TestClient(create_app(settings)) as client:
        authenticate(client)
        cases = {
            "me": "/me",
            "tickets": "/tickets",
            "sprints": "/sprints",
            "dashboard": "/dashboard?project_id=proj-gh",
            "review_cycles": "/review-cycles",
            "review_results": "/reviews/results",
            "reviews": "/reviews",
            "retrospectives": "/retrospectives",
            "worklogs": "/worklogs",
            "leaves": "/leaves",
            "audit_events": "/audit",
            "work_calendars": "/work-calendars",
            "integrations": "/integrations",
        }
        for name, path in cases.items():
            result = client.get("/api/v1" + path)
            assert result.status_code == 200, result.text
            model = RESPONSES["review_assignments" if name == "reviews" else name]
            TypeAdapter(model).validate_json(result.content, strict=True)
