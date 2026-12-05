"""Frozen question and scoring rules for native performance reviews."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, FiniteFloat, StrictFloat, StrictInt, model_validator

from .relational_work import Code, Name, rows

AnswerNumber = Annotated[StrictFloat, Field(allow_inf_nan=False)] | StrictInt
Calculation = Literal["admin", "manager_average"]
MissingPolicy = Literal["exclude", "zero", "require"]


class Question(BaseModel):
    code: Code
    prompt: Name
    required: bool = True
    scored: bool = False
    weight: int = Field(default=1, ge=1, le=100)
    kind: Literal["text", "number", "choice"] = "text"
    section: Name | None = None
    allow_na: bool = False
    options: list[Name] = Field(default_factory=list, max_length=20)
    minimum: FiniteFloat | None = None
    maximum: FiniteFloat | None = None

    @model_validator(mode="after")
    def check_question(self):
        if self.kind == "choice":
            if len(self.options) < 2 or len(set(self.options)) != len(self.options):
                raise ValueError("Choice questions require at least two distinct options")
        elif self.options:
            raise ValueError("Only choice questions support options")
        if self.minimum is not None or self.maximum is not None:
            if self.kind != "number":
                raise ValueError("Only number questions support answer bounds")
            if (
                self.minimum is not None
                and self.maximum is not None
                and self.minimum > self.maximum
            ):
                raise ValueError("Question minimum cannot exceed its maximum")
        return self


class RatingBand(BaseModel):
    label: Name
    min: FiniteFloat


class ScoringPolicy(BaseModel):
    mode: Calculation = "admin"
    min: FiniteFloat = Field(default=0, ge=-1_000_000, le=1_000_000)
    max: FiniteFloat = Field(default=5, ge=-1_000_000, le=1_000_000)
    missing: MissingPolicy = "exclude"
    bands: list[RatingBand] = Field(default_factory=list, max_length=20)
    manager_weights: dict[UUID, Annotated[FiniteFloat, Field(ge=0.01, le=100)]] = Field(
        default_factory=dict, max_length=150
    )

    @model_validator(mode="after")
    def check_scoring_policy(self):
        if self.min >= self.max:
            raise ValueError("Score minimum must be lower than its maximum")
        if self.missing == "zero" and not self.min <= 0 <= self.max:
            raise ValueError("The score range must include zero to use zero for missing scores")
        if self.manager_weights and self.mode != "manager_average":
            raise ValueError("Reviewer weights apply only to manager consolidation")
        if len({band.min for band in self.bands}) != len(self.bands) or any(
            not self.min <= band.min <= self.max for band in self.bands
        ):
            raise ValueError("Rating bands must use distinct thresholds within the score range")
        return self


class ReviewSubmission(BaseModel):
    answers: dict[Code, str | AnswerNumber | None] = Field(default_factory=dict, max_length=50)
    scores: dict[Code, AnswerNumber | None] = Field(default_factory=dict, max_length=50)
    evidence_ids: dict[Code, list[UUID]] = Field(default_factory=dict, max_length=50)


def template_definition(questions: list[Question], scoring: ScoringPolicy) -> dict:
    if len({question.code for question in questions}) != len(questions):
        raise HTTPException(422, "Question codes must be unique")
    return {
        "questions": [
            question.model_dump(mode="json", exclude_none=True) for question in questions
        ],
        "scoring": scoring.model_dump(mode="json"),
    }


def validate_review_submission(
    definition, payload: ReviewSubmission, *, kind: str, draft: bool = False
) -> None:
    questions = {item["code"]: Question.model_validate(item) for item in definition["questions"]}
    policy = ScoringPolicy.model_validate(definition.get("scoring", {}))
    if (
        payload.answers.keys() | payload.scores.keys() | payload.evidence_ids.keys()
    ) - questions.keys():
        raise HTTPException(422, "Unknown review question")
    if sum(len(ids) for ids in payload.evidence_ids.values()) > 50:
        raise HTTPException(422, "A review response may cite up to 50 evidence records")
    for code, question in questions.items():
        if code in payload.answers:
            _validate_answer(question, payload.answers[code], draft=draft)
        elif question.required and not draft:
            raise HTTPException(422, f"Review answer required for {code}")
        if code in payload.scores:
            score = payload.scores[code]
            if (
                not question.scored
                or (kind != "formal" and policy.mode != "manager_average")
                or (score is None and not question.allow_na)
                or (score is not None and not policy.min <= score <= policy.max)
            ):
                raise HTTPException(422, f"Invalid score for {code}")
        elif (
            not draft
            and kind == "formal"
            and policy.mode == "admin"
            and question.scored
            and question.required
        ):
            raise HTTPException(422, f"Required score missing for {code}")


def _validate_answer(question: Question, answer, *, draft: bool) -> None:
    code = question.code
    if answer is None:
        valid = question.allow_na
    elif question.kind == "text":
        valid = (
            isinstance(answer, str)
            and len(answer) <= 12000
            and (draft or not question.required or bool(answer.strip()))
        )
    elif question.kind == "number":
        valid = (
            isinstance(answer, (int, float))
            and (question.minimum is None or answer >= question.minimum)
            and (question.maximum is None or answer <= question.maximum)
        )
    else:
        valid = isinstance(answer, str) and answer in question.options
    if not valid:
        raise HTTPException(422, f"Review answer required, invalid, or too long for {code}")


def _policy_score(scores, question: dict, policy: ScoringPolicy):
    code = question["code"]
    if code in scores:
        return scores[code]
    if policy.missing == "zero":
        return 0
    if policy.missing == "require":
        raise HTTPException(
            409, f"A rating or an explicit not-applicable value is required for {code}"
        )
    return None


def _criterion_average(reviewers, question, policy):
    if not reviewers and policy.missing == "require":
        _policy_score({}, question, policy)
    by_reviewer: dict[UUID, list[float]] = {}
    for review in reviewers:
        score = _policy_score(review["scores"], question, policy)
        if score is not None:
            by_reviewer.setdefault(review["assignee_id"], []).append(score)
    weighted = [
        (sum(scores) / len(scores), policy.manager_weights.get(reviewer_id, 1))
        for reviewer_id, scores in by_reviewer.items()
    ]
    if not weighted:
        return None
    return sum(score * weight for score, weight in weighted) / sum(weight for _, weight in weighted)


def publication_scores(conn, review, formal) -> dict:
    definition = review["definition"]
    policy = ScoringPolicy.model_validate(definition.get("scoring", {}))
    inputs = rows(
        conn,
        """SELECT id,kind,assignee_id,project_id,revision,scores
           FROM review.review_submissions WHERE review_id=%s AND state='submitted'
             AND (kind='feedback' OR id=(
                   SELECT own.id FROM review.review_submissions own
                   WHERE own.review_id=%s AND own.kind='self' AND own.state='submitted'
                   ORDER BY own.revision DESC,own.id LIMIT 1
             )) ORDER BY kind,revision,id""",
        (review["id"], review["id"]),
    )
    reviewers = [item for item in inputs if item["kind"] == "feedback"]
    individual = [
        {
            "id": str(item["id"]),
            "kind": item["kind"],
            "reviewer_id": str(item["assignee_id"]) if item["assignee_id"] else None,
            "project_id": str(item["project_id"]) if item["project_id"] else None,
            "revision": item["revision"],
            "scores": item["scores"],
        }
        for item in inputs
    ]
    individual.append(
        {
            "id": str(formal["id"]),
            "kind": "formal",
            "reviewer_id": str(formal["author_id"]),
            "revision": formal["revision"],
            "scores": formal["scores"],
        }
    )
    criterion_scores = {}
    weighted = []
    for question in definition["questions"]:
        if not question.get("scored"):
            continue
        if policy.mode == "manager_average":
            score = _criterion_average(reviewers, question, policy)
        else:
            score = _policy_score(formal["scores"], question, policy)
        if score is not None:
            criterion_scores[question["code"]] = round(score, 4)
            weighted.append((score, question.get("weight", 1)))
    final = (
        round(sum(score * weight for score, weight in weighted) / sum(w for _, w in weighted), 4)
        if weighted
        else None
    )
    band = next(
        (
            band.label
            for band in sorted(policy.bands, key=lambda item: item.min, reverse=True)
            if final is not None and final >= band.min
        ),
        None,
    )
    return {
        "questions": criterion_scores,
        "weighted_score": final,
        "rating_band": band,
        "scoring": policy.model_dump(mode="json"),
        "individual": individual,
    }
