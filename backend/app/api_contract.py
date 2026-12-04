"""Describe the JSON projections, binary downloads and credentials used by the API."""

from functools import lru_cache

from fastapi import FastAPI
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from .attachments_service import MIME_EXTENSIONS
from .exports_service import MIME
from .response_models import RESPONSES, DomainError

WRITE_METHODS = {"post", "patch", "put", "delete"}
SESSION = {"SessionCookie": []}
WRITE_SESSION = {"SessionCookie": [], "CsrfHeader": [], "CsrfCookie": []}
SCHEMES = {
    "SessionCookie": {
        "type": "apiKey",
        "in": "cookie",
        "name": "af_session",
        "description": "Signed HttpOnly session token issued on password or GitHub login and organisation switch.",
    },
    "CsrfHeader": {
        "type": "apiKey",
        "in": "header",
        "name": "X-CSRF-Token",
        "description": "Copy the current af_csrf cookie value to this header on session writes.",
    },
    "CsrfCookie": {
        "type": "apiKey",
        "in": "cookie",
        "name": "af_csrf",
        "description": "Session-bound token issued alongside af_session.",
    },
    "GitHubSignature": {
        "type": "apiKey",
        "in": "header",
        "name": "X-Hub-Signature-256",
        "description": "sha256= followed by the HMAC-SHA256 of the original body.",
    },
}
DOMAIN_ERROR = {"$ref": "#/components/schemas/DomainError"}
NATIVE_PUBLIC = {
    "/api/v2/auth/login",
    "/api/v2/auth/password-reset",
    "/api/v2/invitations/accept",
}


@lru_cache(maxsize=1)
def _response_schemas():
    types = {**RESPONSES, "domain_error": DomainError}
    schemas, definitions = TypeAdapter.json_schemas(
        [(name, "serialization", TypeAdapter(model)) for name, model in types.items()],
        ref_template="#/components/schemas/{model}",
    )
    return {name: schema for (name, _), schema in schemas.items()}, definitions["$defs"]


def _binary_content(media_types):
    return {mime: {"schema": {"type": "string", "format": "binary"}} for mime in media_types}


def _authentication(operation: dict, name: str, method: str):
    parameters = operation.get("parameters", [])
    protected = any(p.get("in") == "cookie" and p["name"] == "af_session" for p in parameters)
    if protected:
        parameters = [p for p in parameters if (p.get("in"), p["name"]) != ("cookie", "af_session")]
        if parameters:
            operation["parameters"] = parameters
        else:
            operation.pop("parameters", None)
        operation["security"] = [WRITE_SESSION if method in WRITE_METHODS else SESSION]
    elif name == "github_webhook":
        operation["security"] = [{"GitHubSignature": []}]
        operation.setdefault("parameters", []).extend(
            [
                {
                    "in": "header",
                    "name": "X-GitHub-Delivery",
                    "required": True,
                    "schema": {"type": "string", "minLength": 1, "maxLength": 200},
                    "description": "Stable delivery ID used for deduplication.",
                },
                {
                    "in": "header",
                    "name": "X-GitHub-Event",
                    "required": False,
                    "schema": {"type": "string"},
                    "description": "Use issues for issue ingestion. Other events are recorded as ignored.",
                },
            ]
        )
        operation["requestBody"] = {
            "required": True,
            "description": "GitHub delivery payload. Sign the exact request bytes.",
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "repository": {
                                "type": "object",
                                "properties": {"id": {"type": "integer"}},
                                "required": ["id"],
                            },
                            "issue": {"type": "object"},
                        },
                        "required": ["repository"],
                    }
                }
            },
        }
    elif method in WRITE_METHODS and name != "login_route":
        # Public identity endpoints also accept an authenticated browser session. The
        # middleware then checks the CSRF cookie and header exactly as for protected writes.
        operation["security"] = [{}, WRITE_SESSION]
    else:
        operation["security"] = []


def _error_responses(operation: dict):
    responses = operation["responses"]
    responses["4XX"] = {
        "description": "Request rejected by the application.",
        "content": {"application/json": {"schema": DOMAIN_ERROR}},
    }
    if "422" in responses:
        validation = responses["422"]["content"]["application/json"]["schema"]
        responses["422"] = {
            "description": "Invalid request fields or a rejected domain value.",
            "content": {"application/json": {"schema": {"anyOf": [validation, DOMAIN_ERROR]}}},
        }


def _native_security(schema: dict, components: dict) -> None:
    native = {
        path: operations
        for path, operations in schema["paths"].items()
        if path.startswith("/api/v2/")
    }
    if not native:
        return
    components["securitySchemes"].update(
        {
            "NativeSessionCookie": {
                "type": "apiKey",
                "in": "cookie",
                "name": "af_native_session",
            },
            "NativeCsrfHeader": {
                "type": "apiKey",
                "in": "header",
                "name": "X-CSRF-Token",
                "description": "Copy the af_native_csrf cookie into this header.",
            },
        }
    )
    for path, operations in native.items():
        for method, operation in operations.items():
            if path in NATIVE_PUBLIC:
                operation["security"] = []
            elif path.endswith("/webhook"):
                _authentication(operation, "github_webhook", method)
            else:
                security = {"NativeSessionCookie": []}
                if method in WRITE_METHODS:
                    security["NativeCsrfHeader"] = []
                operation["security"] = [security]
            _error_responses(operation)


def install_api_contract(app: FastAPI) -> None:
    """Install on a fully registered application. Keep FastAPI's generated input schemas."""
    original_openapi = app.openapi
    app.openapi_schema = None

    def openapi():
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = original_openapi()
        responses, definitions = _response_schemas()
        components = schema.setdefault("components", {})
        components.setdefault("securitySchemes", {}).update(SCHEMES)
        components.setdefault("schemas", {}).update(definitions)
        _native_security(schema, components)
        for route in app.routes:
            if not isinstance(route, APIRoute) or not route.include_in_schema:
                continue
            if route.path_format.startswith("/api/v2/"):
                continue
            name = route.name
            for verb in route.methods:
                method = verb.lower()
                operation = schema["paths"][route.path_format][method]
                success = operation["responses"][str(route.status_code or 200)]
                if name in responses:
                    success["content"]["application/json"]["schema"] = responses[name]
                elif name == "export_download":
                    success["content"] = _binary_content(MIME.values())
                elif name == "attachment_download_route":
                    success["content"] = _binary_content(MIME_EXTENSIONS)
                if name == "attachment_upload_route":
                    operation["requestBody"] = {
                        "required": True,
                        "content": _binary_content(MIME_EXTENSIONS),
                    }
                _authentication(operation, name, method)
                _error_responses(operation)
                if name in {
                    "github_connect",
                    "github_identity",
                    "integration_sync",
                    "github_webhook",
                    "ticket_create",
                    "ticket_patch",
                }:
                    for status, description in (
                        ("502", "GitHub request failed."),
                        ("503", "Provider configuration unavailable."),
                    ):
                        operation["responses"][status] = {
                            "description": description,
                            "content": {"application/json": {"schema": DOMAIN_ERROR}},
                        }
        return schema

    app.openapi = openapi
