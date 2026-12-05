"""Index bounded UTF-8 passages while retaining full source documents separately."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import boto3
from config import get_settings

root = Path(__file__).resolve().parents[1]/"instance/postgres_knowledge"
settings=get_settings()
session=boto3.Session(profile_name=settings.aws_profile,region_name=settings.aws_region)
s3=session.client("s3")
agent=session.client("bedrock-agent")
state=json.loads((root/"ingestion.json").read_text())
manifest=json.loads((root/"manifest.json").read_text())
old=agent.get_ingestion_job(knowledgeBaseId=settings.bedrock_knowledge_base_id,dataSourceId=state["source_id"],ingestionJobId=state["job_id"])["ingestionJob"]
if old["status"] in {"STARTING","IN_PROGRESS","STOPPING"}:
    print("Previous ingestion still active; retry after it finishes.")
    raise SystemExit(2)
prefix=f"knowledge/v1/organisations/org-demo/delivery/postgres/{state['dataset_id']}/_index/"

def upload(doc):
    raw=s3.get_object(Bucket=settings.s3_bucket,Key=doc["key"])["Body"].read()
    metadata=s3.get_object(Bucket=settings.s3_bucket,Key=doc["key"]+".metadata.json")["Body"].read()
    parts=[]
    text=raw.decode()
    part=""
    for character in text:
        if len((part+character).encode())>1000:
            parts.append(part)
            part=""
        part+=character
    if part: parts.append(part)
    for i,part in enumerate(parts):
        key=f"{prefix}{doc['document_id']}/{i:04d}.txt"
        s3.put_object(Bucket=settings.s3_bucket,Key=key,Body=part.encode(),ContentType="text/plain")
        s3.put_object(Bucket=settings.s3_bucket,Key=key+".metadata.json",Body=metadata,ContentType="application/json")
    return len(parts)

with ThreadPoolExecutor(max_workers=8) as pool:
    counts=list(pool.map(upload,manifest["documents"]))
source=agent.get_data_source(knowledgeBaseId=settings.bedrock_knowledge_base_id,dataSourceId=state["source_id"])["dataSource"]
configuration=source["dataSourceConfiguration"]
configuration["s3Configuration"]["inclusionPrefixes"]=[prefix]
args={key:source[key] for key in ("name","description","vectorIngestionConfiguration") if key in source}
agent.update_data_source(knowledgeBaseId=settings.bedrock_knowledge_base_id,dataSourceId=state["source_id"],dataSourceConfiguration=configuration,dataDeletionPolicy="DELETE",**args)
job=agent.start_ingestion_job(knowledgeBaseId=settings.bedrock_knowledge_base_id,dataSourceId=state["source_id"])["ingestionJob"]
state["job_id"]=job["ingestionJobId"]
state["passages"]=sum(counts)
(root/"ingestion.json").write_text(json.dumps(state))
print(json.dumps(state))
