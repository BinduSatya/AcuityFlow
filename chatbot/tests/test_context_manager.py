import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from memory import session_manager
from memory.context_manager import empty_state, update_state


class ContextManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(session_manager, "DB_PATH", Path(self.temp_dir.name) / "conversations.sqlite3")
        self.db_patch.start()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_resolves_only_known_entities_and_authorized_project_scope(self):
        from services.knowledge_context import dataset
        data = dataset()
        project = data["projects"][0]
        sprint = next(s for s in data["sprints"] if s["project_id"] == project["id"])
        item_id = next(link["ticket_id"] for link in data["project_tickets"] if link["project_id"] == project["id"])
        ticket = next(t for t in data["tickets"] if t["id"] == item_id)
        admin = {"id": "507e3b7e-1c51-5467-bddf-cb7f53d811cf", "display_name": "Alex Morgan"}
        result = update_state(
            empty_state(),
            f"Summarize {sprint['name']} in {project['name']} and explain ticket {ticket['external_key']}",
            admin,
            SimpleNamespace(missing_information=[]),
        )
        active = result["active_context"]
        self.assertEqual(active["project_ids"], [project["id"]])
        self.assertEqual(active["sprint_ids"], [sprint["id"]])
        self.assertEqual(active["ticket_ids"], [ticket["id"]])
        self.assertEqual(active["intent"], "sprint_summary")

    def test_unknown_entity_is_not_added_and_prior_valid_context_is_retained(self):
        prior = empty_state()
        from services.knowledge_context import dataset
        project_id = dataset()["projects"][0]["id"]
        prior["active_context"]["project_ids"] = [project_id]
        result = update_state(
            prior,
            "Continue with imaginary-project-999",
            {"id": "507e3b7e-1c51-5467-bddf-cb7f53d811cf", "display_name": "Alex Morgan"},
            SimpleNamespace(missing_information=[]),
        )
        self.assertEqual(result["active_context"]["project_ids"], [project_id])
        self.assertEqual(result["previous_agent"], "conversation_agent")

    def test_follow_up_keeps_current_intent_and_entities(self):
        prior = empty_state()
        from services.knowledge_context import dataset
        project_id = dataset()["projects"][0]["id"]
        ticket_id = next(link["ticket_id"] for link in dataset()["project_tickets"] if link["project_id"] == project_id)
        prior["active_context"].update({"project_ids": [project_id], "ticket_ids": [ticket_id], "intent": "ticket_explanation"})
        result = update_state(
            prior,
            "What is its current status?",
            {"id": "507e3b7e-1c51-5467-bddf-cb7f53d811cf", "display_name": "Alex Morgan"},
            SimpleNamespace(missing_information=[]),
        )
        self.assertEqual(result["active_context"]["intent"], "ticket_explanation")
        self.assertEqual(result["active_context"]["ticket_ids"], [ticket_id])

    def test_explicit_new_topic_clears_stale_entities(self):
        prior = empty_state()
        prior["active_context"].update({"project_ids": ["proj-gh"], "ticket_ids": ["t-142"], "intent": "ticket_explanation"})
        result = update_state(
            prior,
            "Explain sprint velocity",
            {"display_name": "Alex Morgan"},
            SimpleNamespace(missing_information=[]),
        )
        self.assertEqual(result["active_context"]["intent"], "domain_concept_explanation")
        self.assertEqual(result["active_context"]["ticket_ids"], [])
        self.assertEqual(result["active_context"]["project_ids"], [])

    def test_non_mapped_user_cannot_resolve_legacy_fixture_entities(self):
        result = update_state(
            empty_state(),
            "Tell me about Nova Demo Sprint 04 and ticket #142",
            {"display_name": "A Person Without A Legacy Identity"},
            SimpleNamespace(missing_information=[]),
        )
        self.assertEqual(result["active_context"]["project_ids"], [])
        self.assertEqual(result["active_context"]["sprint_ids"], [])
        self.assertEqual(result["active_context"]["ticket_ids"], [])

    def test_clarification_cannot_be_lost_between_user_actors(self):
        owner_a = "actor-a"
        owner_b = "actor-b"
        created = session_manager.create_conversation(owner_a)
        state = empty_state()
        state["pending_clarification"] = "Which sprint do you mean?"
        session_manager.save_conversation_state(owner_a, created["conversation_id"], state)
        self.assertEqual(session_manager.get_conversation_state(owner_a, created["conversation_id"]), state)
        with self.assertRaises(HTTPException) as exc:
            session_manager.get_conversation_state(owner_b, created["conversation_id"])
        self.assertEqual(exc.exception.status_code, 404)

    def test_agent1_and_agent4_conversation_lists_are_separate(self):
        actor = "same-user"
        unified = session_manager.create_conversation(actor, channel="agent1")
        standalone = session_manager.create_conversation(actor, channel="agent4")
        self.assertEqual([c["conversation_id"] for c in session_manager.list_user_conversations(actor, "agent1")], [unified["conversation_id"]])
        self.assertEqual([c["conversation_id"] for c in session_manager.list_user_conversations(actor, "agent4")], [standalone["conversation_id"]])
        with self.assertRaises(HTTPException):
            session_manager.validate_session_owner(actor, unified["conversation_id"], channel="agent4")

    def test_missing_information_from_executed_agent_becomes_pending_clarification(self):
        answer = SimpleNamespace(missing_information=["Which sprint should I summarize?"])
        result = update_state(empty_state(), "Summarize the sprint", {"display_name": "Alex Morgan"}, answer)
        self.assertEqual(result["pending_clarification"], "Which sprint should I summarize?")


if __name__ == "__main__":
    unittest.main()
