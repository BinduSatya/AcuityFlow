"""Publish a reviewed delivery-only PostgreSQL snapshot to the existing KB."""
import hashlib
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from config import ENV_FILE, aws_session, get_settings

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "knowledge/v1/organisations/org-demo/delivery/postgres/"


def clean(text):
    text = re.sub(r"https?://\S+", "[source link omitted]", str(text or ""))
    text = re.sub(r"(?i)\b(password|secret|token|api[_ -]?key|credential)\s*[:=]\s*\S+", r"\1=[REDACTED]", text)
    text = re.sub(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b", "[REDACTED]", text)
    return text


def snapshot():
    queries = {
        "projects": "SELECT id,name,code,status,timezone,'jira' AS provider_type FROM people.projects",
        "employees": "SELECT id,display_name,status FROM people.users",
        "project_memberships": "SELECT user_id AS employee_id,project_id,upper(role) AS project_role,valid_from,valid_to FROM people.memberships WHERE project_id IS NOT NULL",
        "sprints": "SELECT id,project_id,name,state,start_date,end_date FROM work.sprints",
        "tickets": "SELECT id,title,description,status AS canonical_status,severity,details->'source_ticket'->>'issue_key' AS external_key FROM work.work_items",
        "project_tickets": "SELECT id,id AS ticket_id,project_id FROM work.work_items",
        "ticket_assignments": "SELECT item_id AS project_ticket_id,user_id AS employee_id,valid_from AS started_at,valid_to AS ended_at FROM work.work_assignments",
        "sprint_tickets": "SELECT sprint_id,item_id AS project_ticket_id,removed_at,CASE WHEN metrics->>'remaining_minutes_known'='true' THEN remaining_minutes ELSE NULL END AS remaining_minutes FROM work.sprint_items",
        "ticket_comments": "SELECT item_id AS ticket_id,body FROM work.work_comments",
        "ticket_dependencies": "SELECT item_id AS from_ticket_id,related_id AS to_ticket_id,kind AS relation FROM work.work_links",
    }
    parts = [f"'{key}', (SELECT coalesce(json_agg(t),'[]'::json) FROM ({sql}) t)" for key,sql in queries.items()]
    sql = "BEGIN READ ONLY; SELECT json_build_object(" + ",".join(parts) + "); ROLLBACK;"
    result = subprocess.run(
        ["docker", "compose", "--env-file", str(ENV_FILE), "exec", "-T", "postgres",
         "psql", "-U", "postgres", "-d", "acuityflow", "-qAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, cwd=ROOT, check=True,
    )
    data = json.loads(result.stdout)
    for name in ("ticket_events","pull_requests","ticket_pr_links","project_policy_versions"):
        data[name] = []
    for ticket in data["tickets"]:
        ticket["title"] = clean(ticket["title"])
        ticket["description"] = clean(ticket["description"])
    for comment in data["ticket_comments"]:
        comment["body"] = clean(comment["body"])
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true")
    args_cli = parser.parse_args()
    data = snapshot()
    item_project = {row["ticket_id"]: row["project_id"] for row in data["project_tickets"]}
    key_project = {row["external_key"]:item_project[row["id"]] for row in data["tickets"]}
    data["ticket_dependencies"] = [row for row in data["ticket_dependencies"] if item_project.get(row["from_ticket_id"]) == item_project.get(row["to_ticket_id"])]
    for row in data["tickets"] + data["ticket_comments"]:
        owner = item_project[row.get("ticket_id",row.get("id"))]
        field = "body" if "body" in row else "description"
        mentions = re.findall(r"\bGRR-\d+\b", row.get(field) or "")
        if any(key_project.get(key,owner) != owner for key in mentions):
            row[field] = "[Text referring to another project scope omitted.]"
    directory = ROOT / "instance" / "postgres_knowledge"
    directory.mkdir(parents=True,exist_ok=True)
    version = hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()[:24]
    staged = directory / "snapshot.staged.json"
    staged.write_text(json.dumps({"tables":data,"dataset_id":version},ensure_ascii=False),encoding="utf-8")
    # Render using the existing delivery document builder with the new physical snapshot.
    import services.knowledge_context as context
    context.dataset = lambda: data
    documents = []
    for project in data["projects"]:
        documents.extend(context.project_documents(project["id"]))
    (directory / "review-documents.json").write_text(json.dumps(documents,ensure_ascii=False,indent=2),encoding="utf-8")
    if not args_cli.publish:
        print(json.dumps({"stage_only":True,"documents":len(documents),"tickets":len(data["tickets"]),"dataset_id":version}),flush=True)
        return
    settings = get_settings()
    session = aws_session()
    print("AWS account:",session.client("sts").get_caller_identity()["Account"],"region:",settings.aws_region,flush=True)
    s3 = session.client("s3")
    agent = session.client("bedrock-agent")
    sources = agent.list_data_sources(knowledgeBaseId=settings.bedrock_knowledge_base_id)["dataSourceSummaries"]
    if len(sources) != 1:
        raise RuntimeError("Expected exactly one existing data source before cutover.")
    source_id = sources[0]["dataSourceId"]
    previous = agent.get_data_source(knowledgeBaseId=settings.bedrock_knowledge_base_id,dataSourceId=source_id)["dataSource"]
    (directory / "previous-data-source.json").write_text(json.dumps(previous,default=str,indent=2))
    manifest = []
    for doc in documents:
        pid = doc["project_id"]
        kind = doc["document_type"]
        stable = doc["document_id"].removeprefix(kind+"-")
        relative = {"project":"project/project.md","ticket":f"tickets/{stable}/ticket.md","sprint":f"sprints/{stable}/sprint.md"}[kind]
        key = f"{PREFIX}{version}/projects/{pid}/{relative}"
        text = doc["text"] + "\nSource: current PostgreSQL seed. People, assignments and sprint schedules are synthetic. Historical completion and unknown effort are unavailable.\n"
        digest = hashlib.sha256(text.encode()).hexdigest()
        metadata = {"document_id":doc["document_id"],"project_id":pid,"organisation_id":"org-phase2-demo","dataset_id":version,"document_type":kind,"external_key":doc["external_key"],"content_sha256":digest}
        metadata.update({f"assignee_{uid.replace('-','_')}":True for uid in doc.get("assignee_ids",[])})
        s3.put_object(Bucket=settings.s3_bucket,Key=key,Body=text.encode(),ContentType="text/markdown")
        s3.put_object(Bucket=settings.s3_bucket,Key=key+".metadata.json",Body=json.dumps({"metadataAttributes":metadata}).encode(),ContentType="application/json")
        manifest.append({"key":key,"document_id":doc["document_id"],"sha256":digest})
    (directory / "manifest.json").write_text(json.dumps({"dataset_id":version,"documents":manifest},indent=2))
    jobs = agent.list_ingestion_jobs(knowledgeBaseId=settings.bedrock_knowledge_base_id,dataSourceId=source_id,maxResults=1)["ingestionJobSummaries"]
    (directory / "ingestion.json").write_text(json.dumps({"source_id":source_id,"job_id":jobs[0]["ingestionJobId"],"dataset_id":version}))
    print(json.dumps({"documents":len(documents),"tickets":len(data["tickets"]),"dataset_id":version}),flush=True)
    subprocess.run([sys.executable, "-m", "scripts.index_postgres_passages"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
