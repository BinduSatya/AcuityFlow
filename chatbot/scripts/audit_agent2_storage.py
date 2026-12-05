"""Read-only inventory of Agent 2's configured S3 and Bedrock sources."""
from collections import Counter
import json

import boto3

from config import get_settings
from services.knowledge_context import dataset, project_documents


settings = get_settings()
session = boto3.Session(profile_name=settings.aws_profile, region_name=settings.aws_region)
prefix = "knowledge/v1/organisations/org-demo/delivery/"
s3 = session.client("s3")
counts = Counter()
examples = []
keys = set()
for page in s3.get_paginator("list_objects_v2").paginate(Bucket=settings.s3_bucket, Prefix=prefix):
    for obj in page.get("Contents", []):
        key = obj["Key"]
        keys.add(key)
        counts["objects"] += 1
        counts["metadata" if key.endswith(".metadata.json") else "documents"] += 1
        if len(examples) < 5:
            examples.append(key)
print({"prefix": prefix, "counts": dict(counts), "examples": examples})
fixture_counts = {project["id"]: len(project_documents(project["id"])) for project in dataset()["projects"]}
issues = []
project_counts = Counter()
for key in sorted(keys):
    if key.endswith(".metadata.json"):
        continue
    if key + ".metadata.json" not in keys:
        issues.append("missing metadata sidecar")
        continue
    metadata = json.loads(s3.get_object(Bucket=settings.s3_bucket, Key=key + ".metadata.json")["Body"].read())
    attrs = metadata.get("metadataAttributes", {})
    parts = key.removeprefix(prefix).split("/")
    if len(parts) < 4 or parts[0] != "projects":
        issues.append("unexpected key layout")
        continue
    project_counts[parts[1]] += 1
    if attrs.get("project_id") != parts[1] or attrs.get("organisation_id") != "org-demo" or not attrs.get("document_id"):
        issues.append("invalid scope metadata")
for key in keys:
    if key.endswith(".metadata.json") and key.removesuffix(".metadata.json") not in keys:
        issues.append("orphan metadata sidecar")
print({"s3_project_counts": dict(project_counts), "legacy_fixture_counts": fixture_counts, "metadata_issues": dict(Counter(issues))})

agent = session.client("bedrock-agent")
kb = agent.get_knowledge_base(knowledgeBaseId=settings.bedrock_knowledge_base_id)["knowledgeBase"]
print({"knowledge_base_status": kb["status"], "storage_type": kb.get("storageConfiguration", {}).get("type")})
for source in agent.list_data_sources(knowledgeBaseId=settings.bedrock_knowledge_base_id).get("dataSourceSummaries", []):
    detail = agent.get_data_source(knowledgeBaseId=settings.bedrock_knowledge_base_id, dataSourceId=source["dataSourceId"])["dataSource"]
    config = detail.get("dataSourceConfiguration", {}).get("s3Configuration", {})
    print({"data_source_id": source["dataSourceId"], "status": detail["status"], "inclusion_prefixes": config.get("inclusionPrefixes", []), "bucket_arn": config.get("bucketArn")})
    jobs = agent.list_ingestion_jobs(knowledgeBaseId=settings.bedrock_knowledge_base_id, dataSourceId=source["dataSourceId"], maxResults=1).get("ingestionJobSummaries", [])
    if jobs:
        print({"latest_ingestion_status": jobs[0]["status"], "started_at": str(jobs[0].get("startedAt"))})
