"""Standalone Agent 3 composed from 3A–3D, reusable by Agent 1."""
import json
import re
from pathlib import Path
from strands import Agent
from strands.models import BedrockModel
from agents.orchestrator import _session
from config import get_settings
from services.analytics.catalog_service import load_catalog
from services.analytics.sql_validator import POLICY
from services.knowledge_context import dataset, authorized_project
from tools.analytics_tools import build_analytics_tools
from services.analytics.query_executor import execute_readonly_query
from services.analytics.person_projects import assigned_project_summary
from fastapi import HTTPException

PROMPT = (Path(__file__).resolve().parents[1] / "prompts/analytics_agent.txt").read_text(encoding="utf-8")


def answer_analytics_question(query: str, profile: dict, context: str = "") -> dict:
    data = dataset()
    allowed = []
    for project in data["projects"]:
        try:
            authorized_project(profile["id"], project["id"])
            allowed.append(project)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
    if not allowed:
        return {"response": "Your current database permissions do not grant access to any project.", "evidence": [], "missing_information": ["Authorized project access"]}
    project_ids = {p["id"] for p in allowed}
    if any((p["name"].casefold() in query.casefold() or p["id"].casefold() in query.casefold()) and p["id"] not in project_ids
           for p in data["projects"]):
        return {"response":"You do not have current access to that project. No database query was executed.",
                "evidence":[],"missing_information":["Authorized project access"],"executed":False}
    visible_people_ids = {row["employee_id"] for row in data["project_memberships"] if row["project_id"] in project_ids}
    visible_people = [row for row in data["employees"] if row["id"] in visible_people_ids or row["id"] == profile["id"]]
    person_project_result = assigned_project_summary(
        query, profile=profile, projects=allowed, people=visible_people
    )
    if person_project_result is not None:
        return person_project_result
    if re.search(r"\b(?:how many|count|total number)\b", query, re.IGNORECASE) and re.search(r"\b(?:ticket|tickets|work items)\b", query, re.IGNORECASE):
        lowered = query.casefold()
        status = next((value for phrase, value in (("done", "done"), ("completed", "done"), ("open", "open"),
                                                    ("in progress", "in_progress"), ("todo", "todo"), ("withdrawn", "withdrawn"))
                       if phrase in lowered), None)
        selected = [p for p in allowed if p["name"].casefold() in lowered or p["id"].casefold() in lowered]
        if len(selected) <= 1 and not re.search(r"\bsprint\b", lowered):
            clauses = []
            if selected:
                clauses.append(f"project_id = '{selected[0]['id']}'")
            if status == "open":
                clauses.append("status IN ('todo','in_progress')")
            elif status:
                clauses.append(f"status = '{status}'")
            statement = "SELECT COUNT(*) FROM work.work_items" + (" WHERE " + " AND ".join(clauses) if clauses else "")
            try:
                result = execute_readonly_query(statement, actor_id=profile["id"], organisation_id="org-phase2-demo")
            except ValueError:
                pass
            else:
                scope = selected[0]["name"] if selected else "your accessible projects"
                qualifier = f"currently {status.replace('_',' ')} " if status else ""
                return {"response": f"There are {result['rows'][0][0]} {qualifier}tickets across {scope} [query-1].",
                        "evidence":[{"id":"query-1","sql":statement,**result}],"missing_information":[],"executed":True}
    items = {row["ticket_id"] for row in data["project_tickets"] if row["project_id"] in project_ids}
    people = visible_people_ids
    entities = {
        "projects": allowed,
        "sprints": [row for row in data["sprints"] if row["project_id"] in project_ids],
        "people": [row for row in data["employees"] if row["id"] in people or row["id"] == profile["id"]],
        "tickets": [{key:row.get(key) for key in ("id","external_key","title")} for row in data["tickets"] if row["id"] in items],
    }
    evidence = []
    settings = get_settings()
    model = BedrockModel(model_id=settings.bedrock_model_id,boto_session=_session(),temperature=0.0,max_tokens=2200)
    agent = Agent(model=model,system_prompt=PROMPT,
                  tools=build_analytics_tools(actor_id=profile["id"],organisation_id="org-phase2-demo",evidence=evidence),callback_handler=None)
    result = agent(json.dumps({"question":query,"conversation_context":context,
        "entity_directory":entities,"query_columns":json.loads(POLICY.read_text()),
        "metrics":load_catalog()["metrics"],"caller":profile["id"]},default=str))
    response = re.sub(r"<thinking>.*?</thinking>", "", str(result), flags=re.DOTALL | re.IGNORECASE).strip()
    if not evidence:
        return {"response": response + "\n\nNo database query was executed for this response.", "evidence": [], "missing_information": ["No database calculation executed; clarification or unsupported metric"], "executed": False}
    if not re.search(r"\[query-\d+\]", response):
        response += "\n\nCalculated from " + ", ".join(f"[{item['id']}]" for item in evidence) + "."
    return {"response":response,"evidence":evidence,"missing_information":[],"executed":True}
