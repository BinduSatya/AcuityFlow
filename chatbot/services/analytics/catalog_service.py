"""Local business definitions checked against the approved PostgreSQL schema."""
import json
import re
from pathlib import Path
from typing import Any

from services.analytics.schema_discovery import approved_tables, discover_schema


ROOT = Path(__file__).resolve().parents[2] / "catalog"
FILES = ("domains", "tables", "columns", "relationships", "metrics", "status_definitions", "access_policies")


def load_catalog() -> dict[str, Any]:
    return {name: json.loads((ROOT / f"{name}.json").read_text(encoding="utf-8")) for name in FILES}


def catalog_domains() -> list[dict[str, Any]]:
    data = load_catalog()
    return [{"id": name, **definition} for name, definition in data["domains"].items()]


def catalog_table(name: str) -> dict[str, Any] | None:
    data = load_catalog()
    definition = data["tables"].get(name)
    return {"name": name, **definition, "important_columns": data["columns"].get(name, {})} if definition else None


def catalog_metric(metric_id: str) -> dict[str, Any] | None:
    return next((item for item in load_catalog()["metrics"]["metrics"] if item["metric_id"] == metric_id), None)


def catalog_relationships(name: str) -> list[dict[str, Any]]:
    if name not in load_catalog()["tables"]:
        return []
    return [item for item in load_catalog()["relationships"]["relationships"]
            if any(endpoint == name or endpoint.startswith(name + ".") for endpoint in (item["from"], item["to"]))]


def search_catalog(query: str) -> list[dict[str, Any]]:
    words = set(re.findall(r"[a-z0-9_]+", query.casefold()))
    if not words:
        return []
    results = []
    for name, definition in load_catalog()["tables"].items():
        content = " ".join([name.replace("_", " "), definition.get("description", ""),
                            *definition.get("use_cases", [])]).casefold()
        score = sum(word in content for word in words)
        if score:
            results.append({"table": name, "domain": definition["domain"], "score": score,
                            "description": definition["description"], "grain": definition["grain"]})
    return sorted(results, key=lambda item: (-item["score"], item["table"]))


def validate_catalog(*, live: bool = True) -> dict[str, Any]:
    data = load_catalog()
    errors: list[str] = []
    tables = data["tables"]
    domain_tables = {table for domain in data["domains"].values() for table in domain["tables"]}
    approved = {f"{schema}.{table}" for schema, names in approved_tables().items() for table in names}
    access = set(data["access_policies"]["approved_objects"])
    technical_domains = json.loads((ROOT.parent / "config" / "analytics_domains.json").read_text(encoding="utf-8"))
    technical_domain_tables = {
        domain: {f"{schema}.{table}" for schema, names in mapping.items() for table in names}
        for domain, mapping in technical_domains.items()
    }
    if set(tables) != domain_tables or set(tables) != approved or set(tables) != access:
        errors.append("Catalog, domain registry, access policy and database allowlist must name the same tables.")
    for domain, definition in data["domains"].items():
        if set(definition["tables"]) != technical_domain_tables.get(domain):
            errors.append(f"Semantic and technical domain mapping differ: {domain}")
    for name, definition in tables.items():
        if definition.get("domain") not in data["domains"] or name not in data["domains"].get(definition.get("domain"), {}).get("tables", []):
            errors.append(f"Invalid domain for {name}")
        if not definition.get("grain") or not definition.get("description"):
            errors.append(f"Missing grain or description for {name}")
    if set(data["columns"]) != set(tables):
        errors.append("Column descriptions must cover every cataloged table.")
    metric_ids = set()
    for metric in data["metrics"]["metrics"]:
        metric_id = metric.get("metric_id")
        if metric_id in metric_ids:
            errors.append(f"Duplicate metric: {metric_id}")
        metric_ids.add(metric_id)
        if not set(metric.get("required_tables", [])) <= set(tables):
            errors.append(f"Unapproved table in metric {metric_id}")
        if metric.get("status") == "not_defined" and metric.get("formula") is not None:
            errors.append(f"Undefined metric has a formula: {metric_id}")
    for relation in data["relationships"]["relationships"]:
        for endpoint in (relation["from"], relation["to"]):
            if ".".join(endpoint.split(".")[:2]) not in tables:
                errors.append(f"Unapproved relationship endpoint: {endpoint}")
    if live:
        inventory = discover_schema()
        physical = {f"{item['schema']}.{item['table']}": item for item in inventory["tables"]}
        if set(physical) != set(tables):
            errors.append(f"Physical/catalog mismatch: missing={sorted(set(tables)-set(physical))}, extra={sorted(set(physical)-set(tables))}")
        for relation in data["relationships"]["relationships"]:
            if relation.get("basis") != "physical foreign key":
                continue
            source = relation["from"].split(".")
            target = relation["to"].split(".")
            item = physical.get(".".join(source[:2]))
            expected = f"{target[0]}.{target[1]}"
            if item and not any(c["type"] == "foreign_key" and source[2] in c["definition"] and expected in c["definition"] for c in item["constraints"]):
                errors.append(f"Physical foreign key absent: {relation['from']} -> {relation['to']}")
        for name, descriptions in data["columns"].items():
            if name in physical:
                actual = {column["name"] for column in physical[name]["columns"]}
                for column, meaning in descriptions.items():
                    if column not in actual or not meaning:
                        errors.append(f"Invalid column description: {name}.{column}")
    return {"valid": not errors, "errors": errors, "table_count": len(tables),
            "domain_count": len(data["domains"]), "metric_count": len(metric_ids), "live_checked": live}
