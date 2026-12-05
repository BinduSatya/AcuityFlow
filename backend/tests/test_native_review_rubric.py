from uuid import uuid4

import pytest
from fastapi import HTTPException

from app import relational_review_rubric as rubric


def test_typed_answers_keep_zero_missing_and_not_applicable_distinct():
    question = rubric.Question(
        code="defects", prompt="Verified defects resolved", kind="number", minimum=0, allow_na=True
    )
    definition = rubric.template_definition([question], rubric.ScoringPolicy())
    for answer in (0, None):
        submission = rubric.ReviewSubmission(answers={"defects": answer})
        rubric.validate_review_submission(definition, submission, kind="self")
        assert submission.model_dump()["answers"] == {"defects": answer}
    with pytest.raises(HTTPException, match="required"):
        rubric.validate_review_submission(definition, rubric.ReviewSubmission(), kind="self")
    with pytest.raises(HTTPException, match="invalid"):
        rubric.validate_review_submission(
            definition, rubric.ReviewSubmission(answers={"defects": -1}), kind="self"
        )
    rubric.validate_review_submission(
        definition, rubric.ReviewSubmission(), kind="self", draft=True
    )


def test_manager_consolidation_weights_people_and_ignores_self_ratings(monkeypatch):
    lead, manager = uuid4(), uuid4()
    policy = rubric.ScoringPolicy(
        mode="manager_average",
        manager_weights={lead: 2},
        bands=[rubric.RatingBand(label="Meets expectations", min=2.5)],
    )
    definition = rubric.template_definition(
        [
            rubric.Question(code="quality", prompt="Quality", scored=True),
            rubric.Question(
                code="delivery", prompt="Delivery", scored=True, allow_na=True, weight=2
            ),
        ],
        policy,
    )

    def response(kind, actor, scores):
        return {
            "id": uuid4(),
            "kind": kind,
            "assignee_id": actor,
            "project_id": uuid4(),
            "revision": 1,
            "scores": scores,
        }

    revisions = [
        response("self", None, {"quality": 5, "delivery": 5}),
        response("feedback", lead, {"quality": 2, "delivery": 0}),
        response("feedback", lead, {"quality": 4, "delivery": None}),
        response("feedback", manager, {"quality": 3, "delivery": 4}),
    ]
    monkeypatch.setattr(rubric, "rows", lambda *_: revisions)
    formal = response("formal", None, {"quality": 5, "delivery": 5}) | {"author_id": uuid4()}
    result = rubric.publication_scores(None, {"id": uuid4(), "definition": definition}, formal)
    assert result["questions"] == {"quality": 3.0, "delivery": 1.3333}
    assert result["weighted_score"] == 1.8889
    assert result["rating_band"] is None
    assert result["individual"][0]["scores"] == {"quality": 5, "delivery": 5}


def test_missing_score_policy_distinguishes_omission_and_explicit_not_applicable(monkeypatch):
    question = rubric.Question(code="quality", prompt="Quality", scored=True, allow_na=True)
    formal = {"id": uuid4(), "author_id": uuid4(), "revision": 1, "scores": {}}
    monkeypatch.setattr(rubric, "rows", lambda *_: [])

    def result(policy, scores):
        definition = rubric.template_definition([question], rubric.ScoringPolicy(missing=policy))
        return rubric.publication_scores(
            None, {"id": uuid4(), "definition": definition}, formal | {"scores": scores}
        )["weighted_score"]

    assert result("exclude", {}) is None
    assert result("zero", {}) == 0
    assert result("zero", {"quality": None}) is None
    with pytest.raises(HTTPException, match="rating"):
        result("require", {})
    assert result("require", {"quality": None}) is None


def test_manager_require_policy_rejects_a_waived_empty_feedback_set(monkeypatch):
    question = rubric.Question(code="quality", prompt="Quality", scored=True, allow_na=True)
    definition = rubric.template_definition(
        [question], rubric.ScoringPolicy(mode="manager_average", missing="require")
    )
    formal = {"id": uuid4(), "author_id": uuid4(), "revision": 1, "scores": {}}
    monkeypatch.setattr(rubric, "rows", lambda *_: [])

    with pytest.raises(HTTPException, match="rating"):
        rubric.publication_scores(
            None, {"id": uuid4(), "definition": definition}, formal
        )
