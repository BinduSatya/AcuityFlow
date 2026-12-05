"""Verify ingestion and retrieval, then activate the matching local snapshot."""
import json
from pathlib import Path
import boto3
from config import get_settings

root = Path(__file__).resolve().parents[1] / "instance/postgres_knowledge"
state = json.loads((root / "ingestion.json").read_text())
settings = get_settings()
session = boto3.Session(profile_name=settings.aws_profile,region_name=settings.aws_region)
agent = session.client("bedrock-agent")
job = agent.get_ingestion_job(knowledgeBaseId=settings.bedrock_knowledge_base_id,dataSourceId=state["source_id"],ingestionJobId=state["job_id"])["ingestionJob"]
print(json.dumps({"status":job["status"],"statistics":job.get("statistics"),"failure_summary":str(job.get("failureReasons",[]))[:300]}),flush=True)
if job["status"] != "COMPLETE" or job.get("statistics",{}).get("numberOfDocumentsFailed",0):
    raise SystemExit(2)
runtime = session.client("bedrock-agent-runtime")
response = runtime.retrieve(knowledgeBaseId=settings.bedrock_knowledge_base_id,retrievalQuery={"text":"Rewards recommendation project tickets sprint"},retrievalConfiguration={"vectorSearchConfiguration":{"numberOfResults":10}})
hits = response.get("retrievalResults",[])
if not hits or any(hit.get("metadata",{}).get("dataset_id") != state["dataset_id"] for hit in hits):
    raise SystemExit("Unfiltered retrieval still returns missing or obsolete dataset metadata.")
for old_project in ("proj-gh","proj-manual"):
    old = runtime.retrieve(knowledgeBaseId=settings.bedrock_knowledge_base_id,retrievalQuery={"text":"Sprint tickets"},retrievalConfiguration={"vectorSearchConfiguration":{"numberOfResults":5,"filter":{"equals":{"key":"project_id","value":old_project}}}})
    if old.get("retrievalResults"):
        raise SystemExit("Old project documents remain retrievable.")
(root / "snapshot.json").write_bytes((root / "snapshot.staged.json").read_bytes())
print(json.dumps({"activated":state["dataset_id"],"new_hits":len(hits),"old_project_hits":0}),flush=True)
