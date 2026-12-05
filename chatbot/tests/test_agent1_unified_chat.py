import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from memory import session_manager
from schemas.knowledge_output import KnowledgeAnswer
from schemas.routing_output import RoutingPlan


def make_plan(*agents, intent="demo_intent"):
    return RoutingPlan(
        intent=intent,
        summary="test route",
        entities={"ticket": "#142"},
        required_agents=list(agents),
        execution_mode="single",
        requires_entity_resolution=False,
        clarification_questions=[],
        rationale="unit test",
    )


class Agent1UnifiedChatTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(session_manager, "DB_PATH", Path(self.temp_dir.name) / "chat.sqlite3")
        self.db_patch.start()
        self.client = TestClient(app)
        login = self.client.post("/api/demo/login", json={"user_id": "507e3b7e-1c51-5467-bddf-cb7f53d811cf"})
        self.assertEqual(login.status_code, 200)

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def start_chat(self):
        result = self.client.post("/api/agent1/conversations")
        self.assertEqual(result.status_code, 200)
        return result.json()["conversation_id"]

    def test_knowledge_request_executes_agent2_and_persists_verified_sources(self):
        conversation_id = self.start_chat()
        answer = KnowledgeAnswer(answer="Ticket #142 is done.", findings=[], missing_information=[])
        sources = [{"document_id": "ticket-pt-142", "external_key": "#142"}]
        with (
            patch("main.get_relevant_context", return_value=[]),
            patch("main.save_user_message"),
            patch("main.save_assistant_message"),
            patch("main.plan_request", return_value=make_plan("knowledge_agent", intent="ticket_explanation")),
            patch("main.answer_knowledge_question", return_value=(answer, sources, "local_fixture")) as knowledge,
        ):
            response = self.client.post(
                f"/api/agent1/conversations/{conversation_id}/messages",
                json={"request_id": "test-a2", "query": "Tell me about ticket GRR-12"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertIn("Ticket #142 is done.", payload["response"])
        self.assertEqual(payload["agents_used"], ["knowledge_agent", "response_synthesis_agent"])
        knowledge.assert_called_once()
        state = self.client.get(f"/api/agent1/conversations/{conversation_id}/messages").json()["conversation_state"]
        self.assertEqual(state["previous_agent"], "knowledge_agent")
        self.assertEqual(state["last_response_source_ids"], ["ticket-pt-142"])

    def test_analytics_request_executes_agent3(self):
        conversation_id = self.start_chat()
        with (
            patch("main.get_relevant_context", return_value=[]),
            patch("main.save_user_message"),
            patch("main.save_assistant_message"),
            patch("main.plan_request", return_value=make_plan("analytics_agent", intent="sprint_metrics")),
            patch("main.answer_knowledge_question") as knowledge,
            patch("main.answer_analytics_question", return_value={"response":"There are 89 visible tickets [query-1].", "missing_information":[], "executed":True, "evidence":[{"id":"query-1", "sql":"SELECT COUNT(*) FROM work.work_items", "columns":["count"], "rows":[[89]]}]}) as analytics,
            patch("main.respond_conversationally") as conversation,
        ):
            response = self.client.post(
                f"/api/agent1/conversations/{conversation_id}/messages",
                json={"request_id": "test-a3", "query": "How many tickets are open?"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["agent3_selection"], ["Agent 3 — Analytics Agent"])
        self.assertEqual(payload["agents_used"], ["analytics_agent", "response_synthesis_agent"])
        self.assertIn("89", payload["response"])
        analytics.assert_called_once()
        knowledge.assert_not_called()
        conversation.assert_not_called()

    def test_conversation_request_uses_agent4_with_selected_profile_context(self):
        conversation_id = self.start_chat()
        answer = SimpleNamespace(
            response="Hello, Alex. I can help with AcuityFlow questions.",
            response_type="greeting",
            requires_rerouting=False,
            suggested_agent=None,
            missing_information=[],
        )
        with (
            patch("main.get_relevant_context", return_value=[]),
            patch("main.save_user_message"),
            patch("main.save_assistant_message"),
            patch("main.plan_request", return_value=make_plan("conversation_agent", intent="greeting")),
            patch("main.respond_conversationally", return_value=answer) as conversation,
        ):
            response = self.client.post(
                f"/api/agent1/conversations/{conversation_id}/messages",
                json={"request_id": "test-a4", "query": "Hello!"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Hello, Alex", response.json()["response"])
        agent_request = conversation.call_args.args[0]
        self.assertEqual(agent_request.user_context.display_name, "Alex Morgan")

    def test_agent4_fresh_data_request_hands_off_inside_agent1(self):
        conversation_id = self.start_chat()
        reroute = SimpleNamespace(
            response="Contact Agent 2 to get employee data.",
            response_type="reroute_required", requires_rerouting=True,
            suggested_agent="analytics_agent", missing_information=[],
        )
        with (
            patch("main.get_relevant_context", return_value=[]),
            patch("main.save_user_message"),
            patch("main.save_assistant_message"),
            patch("main.plan_request", return_value=make_plan("conversation_agent", intent="people_question")),
            patch("main.respond_conversationally", return_value=reroute),
            patch("main.answer_analytics_question", return_value={
                "response": "The seed has no direct reporting relationship. No database query was executed.",
                "missing_information": ["Direct reporting relationship"], "evidence": [],
            }) as analytics,
        ):
            response = self.client.post(
                f"/api/agent1/conversations/{conversation_id}/messages",
                json={"request_id": "test-handoff", "query": "Which employees report to me?"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["agents_used"], ["analytics_agent", "response_synthesis_agent"])
        self.assertNotIn("Contact Agent 2", payload["response"])
        analytics.assert_called_once()

    def test_agent1_conversation_is_not_visible_in_agent4_tab(self):
        conversation_id = self.start_chat()
        agent1 = self.client.get("/api/agent1/conversations").json()["conversations"]
        agent4 = self.client.get("/api/conversations").json()["conversations"]
        self.assertIn(conversation_id, [item["conversation_id"] for item in agent1])
        self.assertNotIn(conversation_id, [item["conversation_id"] for item in agent4])


if __name__ == "__main__":
    unittest.main()
