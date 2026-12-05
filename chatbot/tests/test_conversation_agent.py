import unittest
from unittest.mock import patch

from agents.conversation_agent import respond
from schemas.conversation_input import ConversationRequest
from schemas.conversation_output import ConversationOutput
from services.capability_registry import capability_context


class FakeAgent:
    def __init__(self, result):
        self.result = result

    def structured_output(self, *_args, **_kwargs):
        return self.result


class ConversationAgentTests(unittest.TestCase):
    def test_reroute_result_never_claims_that_a_handoff_is_running(self):
        model_result = ConversationOutput(
            response_type="reroute_required",
            response="Please wait while I connect you to the specialist.",
            requires_rerouting=True,
        )
        with patch("agents.conversation_agent.make_conversation_agent", return_value=FakeAgent(model_result)):
            result = respond(
                ConversationRequest(query="Summarize Sprint 04"),
                capability_context(),
            )
        self.assertIn("no specialist handoff has been made", result.response)
        self.assertNotIn("Please wait", result.response)


if __name__ == "__main__":
    unittest.main()
