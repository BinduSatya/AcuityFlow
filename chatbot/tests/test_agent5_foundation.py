"""5A/5B contract, authority and deterministic integration checks."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents.response_synthesis_agent import finalize_response
from schemas.agent5 import SpecialistOutput
from schemas.knowledge_output import KnowledgeFinding
from services.response import authority
from services.response.output_normalizer import (
    normalize_analytics_output, normalize_conversation_output,
    normalize_knowledge_output,
)


class Agent5FoundationTests(unittest.TestCase):
    def test_critical_source_authority_cannot_be_changed_by_config(self):
        rules = authority.evidence_authority()
        self.assertEqual(rules["ticket_count"].primary_source, "postgresql")
        self.assertFalse(rules["blocker_explanation"].allow_inference)
        altered = {key: value.model_dump() for key, value in rules.items()}
        altered["ticket_count"]["primary_source"] = "knowledge_base"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "authority.json"
            path.write_text(json.dumps(altered), encoding="utf-8")
            authority.evidence_authority.cache_clear()
            with patch.object(authority, "AUTHORITY_PATH", path), self.assertRaisesRegex(ValueError, "ticket_count"):
                authority.evidence_authority()
        authority.evidence_authority.cache_clear()

    def test_knowledge_adapter_keeps_only_returned_source_ids(self):
        result = {
            "answer": "GRR-12 has documented requirements.",
            "findings": [KnowledgeFinding(claim="Documented requirements", source_ids=["ticket-a", "invented"])],
            "sources": [{"document_id": "ticket-a", "external_key": "GRR-12",
                         "source_url": "https://example.test/GRR-12"}],
            "missing_information": [], "retrieval_mode": "bedrock_knowledge_base",
        }
        normalized = normalize_knowledge_output(result, actor_id="unused")
        self.assertEqual(normalized.findings[0].source_ids, ["ticket-a"])
        self.assertEqual(normalized.sources[0].ticket_key, "GRR-12")

    def test_analytics_adapter_requires_auditable_rows(self):
        bad = normalize_analytics_output({"response": "There are 3 tickets.",
                                          "executed": True, "evidence": [{"id": "query-1"}]})
        self.assertEqual(bad.status, "unavailable")
        self.assertNotIn("3 tickets", bad.response)
        good = normalize_analytics_output({"response": "There are 3 tickets [query-1].",
                                           "executed": True, "evidence": [{"id": "query-1",
                                           "sql": "SELECT COUNT(*) FROM work.work_items",
                                           "columns": ["count"], "rows": [[3]]}]})
        self.assertEqual(good.status, "success")
        self.assertEqual(good.queries[0].rows, [[3]])

    def test_mixed_partial_response_and_conversation_bypass(self):
        knowledge = SpecialistOutput(agent="knowledge_agent", status="success",
                                     response="The ticket describes a notification dependency.",
                                     source_type="knowledge_base")
        analytics = SpecialistOutput(agent="analytics_agent", status="error",
                                     response="The current count is unavailable.",
                                     source_type="unavailable", missing_information=["Current count"])
        result = finalize_response([knowledge, analytics])
        self.assertEqual(result.status, "partial_success")
        self.assertIn("notification dependency", result.response)
        self.assertIn("count is unavailable", result.response)
        self.assertFalse(result.llm_invoked)
        greeting = normalize_conversation_output(type("Greeting", (), {
            "response": "Hello.", "missing_information": []})())
        self.assertEqual(finalize_response([greeting]).response, "Hello.")


if __name__ == "__main__":
    unittest.main()
