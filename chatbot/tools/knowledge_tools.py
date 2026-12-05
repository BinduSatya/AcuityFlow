import json
import hashlib
from typing import Any

import boto3
from botocore.exceptions import ClientError
from strands import tool

from agents.orchestrator import _session
from config import get_settings
from services.knowledge_context import document_by_id, list_documents, search_fixture, authorized_project, knowledge_snapshot, knowledge_manifest


def build_knowledge_tools(project_id: str, viewer_id: str, project_role: str, used_sources: dict[str, dict[str, Any]]):
    settings = get_settings()
    session = _session()
    kb_id = settings.bedrock_knowledge_base_id
    bucket = settings.s3_bucket
    runtime = session.client("bedrock-agent-runtime", region_name=settings.aws_region) if kb_id else None
    s3 = session.client("s3", region_name=settings.aws_region) if bucket else None
    assignee_scope = viewer_id if project_role == "CONTRIBUTOR" else ""
    snapshot_id = knowledge_snapshot()["dataset_id"]
    manifest = {item["document_id"]: item for item in knowledge_manifest()["documents"]}

    def record(source: dict[str, Any]) -> dict[str, Any]:
        document_id = str(source.get("document_id") or source.get("documentId") or source.get("id") or "unknown")
        source["document_id"] = document_id
        previous = used_sources.get(document_id, {})
        used_sources[document_id] = {
            "document_id": document_id,
            "external_key": source.get("external_key") or source.get("externalKey") or previous.get("external_key") or document_id,
            "source_url": source.get("source_url") or source.get("sourceUrl") or previous.get("source_url"),
            "document_type": source.get("document_type") or source.get("documentType") or previous.get("document_type"),
        }
        return source

    @tool
    def search_knowledge(query: str, number_of_results: int = 6) -> str:
        """Search delivery knowledge for evidence in the pre-authorized project scope.

        Args:
            query: A focused semantic search phrase based on the user's question.
            number_of_results: Maximum evidence results to return, from 1 to 10.
        """
        limit = max(1, min(int(number_of_results), 10))
        authorized_project(viewer_id, project_id)
        if not runtime:
            hits = search_fixture(project_id, query, limit, assignee_scope)
            results = [record({**hit, "content": hit["text"]}) for hit in hits]
            return json.dumps({
                "mode": "local_fixture", "results": results,
                "scope_limited": bool(assignee_scope),
                "note": "No hits in this contributor's assigned-ticket scope does not mean no project-wide record exists.",
            }, ensure_ascii=False)

        filters = [
            {"equals": {"key": "organisation_id", "value": "org-phase2-demo"}},
            {"equals": {"key": "dataset_id", "value": snapshot_id}},
            {"equals": {"key": "project_id", "value": project_id}},
        ]
        if assignee_scope:
            if settings.bedrock_vector_store == "s3_vectors":
                # Bedrock's listContains retrieval filter is OpenSearch Serverless only.
                # Boolean metadata flags also work with S3 Vectors' scalar filter types.
                metadata_key = f"assignee_{assignee_scope.replace('-', '_')}"
                filters.append({"equals": {"key": metadata_key, "value": True}})
            else:
                filters.append({"listContains": {"key": "assignee_ids", "value": assignee_scope}})
        response = runtime.retrieve(
            knowledgeBaseId=kb_id,
            retrievalQuery={"text": query},
            retrievalConfiguration={"vectorSearchConfiguration": {
                "numberOfResults": limit,
                "filter": {"andAll": filters},
            }},
        )
        results = []
        for hit in response.get("retrievalResults", []):
            metadata = hit.get("metadata") or {}
            doc_id = metadata.get("document_id")
            if metadata.get("project_id") != project_id or metadata.get("dataset_id") != snapshot_id or metadata.get("organisation_id") != "org-phase2-demo":
                continue
            if doc_id not in manifest or metadata.get("content_sha256") != manifest[doc_id]["sha256"] or not document_by_id(project_id, doc_id, assignee_scope):
                continue
            content = hit.get("content") or {}
            source = {
                "document_id": metadata.get("document_id") or metadata.get("project_ticket_id") or metadata.get("sprint_id") or metadata.get("project_id") or "unknown",
                "external_key": metadata.get("external_key"),
                "source_url": metadata.get("source_url"),
                "document_type": metadata.get("document_type"),
                "content": content.get("text", ""),
                "score": hit.get("score"),
            }
            results.append(record(source))
        return json.dumps({
            "mode": "bedrock_knowledge_base", "results": results,
            "scope_limited": bool(assignee_scope),
            "note": "No hits in this contributor's assigned-ticket scope does not mean no project-wide record exists.",
        }, ensure_ascii=False)

    @tool
    def get_document(document_id: str) -> str:
        """Get the complete content for an exact document in the authorized project only.

        Args:
            document_id: Stable ID such as ticket-pt-142, project-proj-gh, or sprint-sprint-04.
        """
        authorized_project(viewer_id, project_id)
        if not runtime:
            doc = document_by_id(project_id, document_id, assignee_scope)
            if not doc:
                return json.dumps({"found": False, "document_id": document_id})
            record(doc)
            return json.dumps({"found": True, **doc}, ensure_ascii=False)

        if not s3:
            return json.dumps({"found": False, "error": "ACUITYFLOW_S3_BUCKET is not configured."})
        if not document_by_id(project_id, document_id, assignee_scope):
            return json.dumps({"found": False, "document_id": document_id})
        doc_ref = document_by_id(project_id, document_id, assignee_scope) or {}
        if document_id.startswith("ticket-"):
            obj_key = f"knowledge/v1/organisations/org-demo/delivery/projects/{project_id}/tickets/{document_id.removeprefix('ticket-')}/ticket.md"
        elif document_id.startswith("project-") and document_id == f"project-{project_id}":
            obj_key = f"knowledge/v1/organisations/org-demo/delivery/projects/{project_id}/project/project.md"
        elif document_id.startswith("sprint-"):
            sprint_id = document_id.removeprefix("sprint-")
            obj_key = f"knowledge/v1/organisations/org-demo/delivery/projects/{project_id}/sprints/{sprint_id}/sprint.md"
        elif document_id.startswith("policy-"):
            policy_id = document_id.removeprefix("policy-")
            obj_key = f"knowledge/v1/organisations/org-demo/delivery/projects/{project_id}/policies/{policy_id}/policy.md"
        else:
            return json.dumps({"found": False, "document_id": document_id})
        if document_id not in manifest:
            return json.dumps({"found": False, "document_id": document_id})
        obj_key = manifest[document_id]["key"]
        try:
            response = s3.get_object(Bucket=bucket, Key=obj_key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                return json.dumps({"found": False, "document_id": document_id})
            raise
        body = response["Body"].read()
        if hashlib.sha256(body).hexdigest() != manifest[document_id]["sha256"]:
            return json.dumps({"found": False, "error": "Document revision does not match the active database snapshot."})
        record({
            "document_id": document_id,
            "external_key": doc_ref.get("external_key"),
            "source_url": doc_ref.get("source_url"),
            "document_type": doc_ref.get("document_type"),
        })
        return json.dumps({"found": True, "document_id": document_id, "content": body.decode("utf-8")}, ensure_ascii=False)

    @tool
    def list_matching_documents(assignee_id: str = "", sprint_id: str = "") -> str:
        """List all matching ticket document IDs in the fixed project scope; use this for exhaustive summaries.

        Args:
            assignee_id: Optional employee ID from the demo dataset.
            sprint_id: Optional sprint ID from the demo dataset.
        """
        authorized_project(viewer_id, project_id)
        docs = list_documents(project_id, assignee_id.strip(), sprint_id.strip(), assignee_scope)
        return json.dumps({"documents": [record({k: v for k, v in doc.items() if k != "text"}) for doc in docs]}, ensure_ascii=False)

    return [search_knowledge, get_document, list_matching_documents]
