"""Offline checks for AI review suggestions: rule fallback, parsing and score guards."""

from types import SimpleNamespace

from app import chat_bedrock
from app.relational_review_rubric import Question, ScoringPolicy
from app.relational_review_workspace import _generate, _parse

EVIDENCE = [
    {"id": "e1", "summary": "Worklog on 2026-11-02 (120 minutes)"},
    {"id": "e2", "summary": "Worklog on 2026-11-03 (60 minutes)"},
]


def _settings(model=""):
    return SimpleNamespace(
        review_bedrock_model_id=model,
        review_bedrock_region="",
        chatbot_bedrock_model_id="",
        google_chat_bedrock_model_id="",
        google_chat_bedrock_region="",
    )


def _context(can_score=True, evidence=EVIDENCE):
    return {
        "employee_name": "Asha",
        "period": "2026-11-01 to 2026-11-30",
        "question": Question(code="delivery", prompt="What shipped?", scored=True),
        "policy": ScoringPolicy(min=0, max=5),
        "can_score": can_score,
        "evidence": evidence,
    }


def test_rules_fallback_when_no_model_is_configured():
    result = _generate(_settings(), _context(), "formal")
    assert result["source"] == "rules"
    assert result["score"] is None
    assert "[Evidence 1]" in result["text"] and "[Evidence 2]" in result["text"]


def test_no_evidence_is_reported_without_calling_the_model(monkeypatch):
    monkeypatch.setattr(
        chat_bedrock, "converse", lambda *a, **k: (_ for _ in ()).throw(AssertionError)
    )
    result = _generate(_settings("model-x"), _context(evidence=[]), "self")
    assert result["insufficient_evidence"] is True and result["score"] is None


def test_bedrock_suggestion_keeps_only_permitted_in_range_scores(monkeypatch):
    replies = iter(
        [
            '{"text": "Delivered two fixes [Evidence 1]", "score": 4, "insufficient_evidence": false}',
            '{"text": "Draft", "score": 9}',
            '{"text": "Draft", "score": 3}',
        ]
    )
    monkeypatch.setattr(chat_bedrock, "converse", lambda *a, **k: next(replies))
    first = _generate(_settings("model-x"), _context(), "formal")
    assert (first["source"], first["model"], first["score"]) == ("bedrock", "model-x", 4)
    assert _generate(_settings("model-x"), _context(), "formal")["score"] is None
    assert _generate(_settings("model-x"), _context(can_score=False), "self")["score"] is None


def test_unparseable_model_output_falls_back_to_rules(monkeypatch):
    monkeypatch.setattr(chat_bedrock, "converse", lambda *a, **k: "not json")
    assert _generate(_settings("model-x"), _context(), "formal")["source"] == "rules"
    assert _parse('Here you go: {"text": "ok", "score": null}') == {"text": "ok", "score": None}
    assert _parse('{"score": 3}') is None
