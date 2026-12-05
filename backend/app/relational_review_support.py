"""Scoped evidence, draft suggestions, and goals for native reviews."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, StringConstraints

from .relational_work import Code, Name, Version, audit, required, row, rows, secured

router = APIRouter(prefix="/api/v2")
GoalState = Literal["active", "completed", "cancelled"]
GoalText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class DraftSuggestion(BaseModel):
    question_code: Code
    evidence_ids: list[UUID] = Field(min_length=1, max_length=10)
    assignment_id: UUID | None = None


class GoalCreate(BaseModel):
    objective: GoalText
    target: GoalText
    due_date: date | None = None


class GoalUpdate(BaseModel):
    version: Version
    progress: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    state: GoalState | None = None
    note: Name | None = None


def _context(conn, review_id, actor, *, lock=False):
    # Resolve locally because the core review lifecycle also calls these helpers.
    from .relational_reviews import review_context

    review = review_context(conn, review_id, lock=lock)
    if review["organisation_id"] != actor.organisation_id:
        raise HTTPException(404, "Review not found")
    return review


def _participant(review, actor) -> bool:
    return review["employee_id"] == actor.user_id or (
        review["admin_id"] == actor.user_id and "ADMIN" in actor.roles
    )


def _manager_assignment(conn, review, actor, assignment_id=None):
    if "review.feedback" not in actor.permissions:
        raise HTTPException(404, "Review assignment not found")
    return required(
        row(
            conn,
            """SELECT id,project_id FROM review.review_submissions
               WHERE review_id=%s AND kind='feedback' AND assignee_id=%s
                 AND project_id IS NOT NULL
                 AND state IN ('draft','submitted') AND (%s::uuid IS NULL OR id=%s)
               ORDER BY id LIMIT 1""",
            (review["id"], actor.user_id, assignment_id, assignment_id),
        ),
        "Review assignment",
    )


def _evidence_rows(conn, review, *, project_id=None, evidence_ids=None, limit=50, offset=0):
    return rows(
        conn,
        """SELECT e.id,e.source_kind,e.source_id,e.source_revision AS revision,
                  e.project_id,e.occurred_at,e.content
           FROM intelligence.evidence e
           JOIN people.users u ON u.id=e.employee_id
           WHERE e.employee_id=%s AND u.organisation_id=%s
             AND e.source_kind='work_entry' AND e.visibility='employee'
             AND (e.content->>'business_date') BETWEEN %s AND %s
             AND (%s::uuid IS NULL OR e.project_id=%s)
             AND (%s::uuid[] IS NULL OR e.id=ANY(%s))
             AND (e.project_id IS NULL OR EXISTS (
                   SELECT 1 FROM people.projects p
                   WHERE p.id=e.project_id AND p.organisation_id=u.organisation_id
             ))
           ORDER BY e.occurred_at DESC,e.id LIMIT %s OFFSET %s""",
        (
            review["employee_id"],
            review["organisation_id"],
            review["period_start"].isoformat(),
            review["period_end"].isoformat(),
            project_id,
            project_id,
            evidence_ids,
            evidence_ids,
            limit,
            offset,
        ),
    )


def _evidence_reference(record) -> dict:
    summary = record["content"]
    label = str(summary.get("kind", "work entry")).replace("_", " ").capitalize()
    date_text = summary.get("business_date")
    minutes = summary.get("minutes")
    if date_text:
        label += f" on {date_text}"
    if isinstance(minutes, (int, float)):
        label += f" ({minutes} minutes)"
    return {
        "id": str(record["id"]),
        "revision": record["revision"],
        "source_kind": record["source_kind"],
        "source_id": str(record["source_id"]),
        "project_id": str(record["project_id"]) if record["project_id"] else None,
        "occurred_at": record["occurred_at"].isoformat(),
        "summary": label,
    }


def _evidence_scope(conn, review, actor, assignment_id):
    if assignment_id:
        return _manager_assignment(conn, review, actor, assignment_id)["project_id"]
    if not _participant(review, actor):
        raise HTTPException(404, "Select a review assignment to see its evidence")
    return None


def _selected_evidence(conn, review, ids, *, project_id=None):
    distinct = list(dict.fromkeys(ids))
    if not distinct:
        return {}
    records = {
        item["id"]: _evidence_reference(item)
        for item in _evidence_rows(
            conn, review, project_id=project_id, evidence_ids=distinct, limit=len(distinct)
        )
    }
    if set(records) != set(distinct):
        raise HTTPException(
            422, "One or more selected evidence records are unavailable in this scope"
        )
    return records


def submission_evidence(conn, review, actor, evidence_ids, assignment=None) -> dict:
    """Validate and freeze exact, scoped evidence references for each response."""
    if not evidence_ids:
        return {}
    if assignment:
        if not assignment.get("project_id") or assignment.get("assignee_id") != actor.user_id:
            raise HTTPException(404, "Review assignment not found")
        project_id = assignment["project_id"]
    else:
        if not _participant(review, actor):
            raise HTTPException(404, "Review not found")
        project_id = None
    records = _selected_evidence(
        conn,
        review,
        [item for items in evidence_ids.values() for item in items],
        project_id=project_id,
    )
    return {
        code: [records[item] for item in dict.fromkeys(ids)]
        for code, ids in evidence_ids.items()
        if ids
    }


def publication_evidence(conn, review, formal) -> list[dict]:
    selected = rows(
        conn,
        """SELECT access_scope->'evidence' AS evidence FROM review.review_submissions
           WHERE review_id=%s AND state='submitted'
             AND (kind='feedback' OR id=%s OR id=(
                   SELECT own.id FROM review.review_submissions own
                   WHERE own.review_id=%s AND own.kind='self' AND own.state='submitted'
                   ORDER BY own.revision DESC,own.id LIMIT 1
             )) ORDER BY id""",
        (review["id"], formal["id"], review["id"]),
    )
    unique = {
        item["id"]: item
        for submission in selected
        for references in (submission["evidence"] or {}).values()
        for item in references
    }
    if unique:
        return list(unique.values())
    # Reviews submitted without citations retain the eligible period evidence snapshot.
    return [_evidence_reference(item) for item in _evidence_rows(conn, review, limit=1000)]


def publication_goals(conn, review) -> list[dict]:
    return jsonable_encoder(
        rows(
            conn,
            """SELECT id,version,objective,target,due_date,state,progress
               FROM review.goals WHERE review_id=%s ORDER BY created_at,id""",
            (review["id"],),
        )
    )


@router.get("/reviews/{review_id}/evidence")
def review_evidence(
    review_id: UUID,
    request: Request,
    assignment_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        review = _context(conn, review_id, actor)
        project_id = _evidence_scope(conn, review, actor, assignment_id)
        return [
            _evidence_reference(item)
            for item in _evidence_rows(
                conn, review, project_id=project_id, limit=limit, offset=offset
            )
        ]

    return secured(request, "review.read", load)


@router.get("/reviews/{review_id}/evidence/{evidence_id}")
def review_evidence_record(
    review_id: UUID, evidence_id: UUID, request: Request, assignment_id: UUID | None = None
):
    def load(conn, actor):
        review = _context(conn, review_id, actor)
        project_id = _evidence_scope(conn, review, actor, assignment_id)
        records = _evidence_rows(conn, review, project_id=project_id, evidence_ids=[evidence_id])
        return _evidence_reference(required(records[0] if records else None, "Review evidence"))

    return secured(request, "review.read", load)


@router.post("/reviews/{review_id}/draft-suggestion")
def draft_suggestion(review_id: UUID, payload: DraftSuggestion, request: Request):
    def generate(conn, actor):
        review = _context(conn, review_id, actor)
        project_id = _evidence_scope(conn, review, actor, payload.assignment_id)
        if not any(
            question["code"] == payload.question_code
            for question in review["definition"]["questions"]
        ):
            raise HTTPException(422, "Review question not found")
        evidence = list(
            _selected_evidence(conn, review, payload.evidence_ids, project_id=project_id).values()
        )
        statement = "\n".join(
            f"{item['summary']} [Evidence {i}]" for i, item in enumerate(evidence, start=1)
        )
        return {"text": statement, "evidence": evidence}

    return secured(request, "review.read", generate)


def _goal_result(conn, goal):
    history = rows(
        conn,
        """SELECT version,actor_id,state,progress,note,recorded_at
           FROM review.goal_progress WHERE goal_id=%s ORDER BY version""",
        (goal["id"],),
    )
    return {**goal, "history": history}


def _record_goal(conn, actor, goal, note=None):
    conn.execute(
        """INSERT INTO review.goal_progress (goal_id,version,actor_id,state,progress,note)
           VALUES (%s,%s,%s,%s,%s,%s)""",
        (goal["id"], goal["version"], actor.user_id, goal["state"], goal["progress"], note),
    )
    return _goal_result(conn, goal)


@router.get("/reviews/{review_id}/goals")
def review_goals(review_id: UUID, request: Request):
    def load(conn, actor):
        review = _context(conn, review_id, actor)
        if not _participant(review, actor):
            _manager_assignment(conn, review, actor)
        goals = rows(
            conn,
            "SELECT * FROM review.goals WHERE review_id=%s ORDER BY created_at,id",
            (review_id,),
        )
        return [_goal_result(conn, goal) for goal in goals]

    return secured(request, "review.read", load)


@router.post("/reviews/{review_id}/goals", status_code=201)
def create_goal(review_id: UUID, payload: GoalCreate, request: Request):
    def create(conn, actor):
        review = _context(conn, review_id, actor, lock=True)
        if not _participant(review, actor):
            raise HTTPException(404, "Review not found")
        goal = row(
            conn,
            """INSERT INTO review.goals
               (review_id,employee_id,objective,target,due_date,state,progress)
               VALUES (%s,%s,%s,jsonb_build_object('description',%s::text),%s,'active',0)
               RETURNING *""",
            (review_id, review["employee_id"], payload.objective, payload.target, payload.due_date),
        )
        audit(conn, actor, "review_goal", "created", goal)
        return _record_goal(conn, actor, goal)

    return secured(request, "review.read", create)


@router.patch("/reviews/{review_id}/goals/{goal_id}")
def update_goal(review_id: UUID, goal_id: UUID, payload: GoalUpdate, request: Request):
    def update(conn, actor):
        review = _context(conn, review_id, actor, lock=True)
        if not _participant(review, actor):
            raise HTTPException(404, "Review not found")
        previous = required(
            row(
                conn,
                "SELECT * FROM review.goals WHERE id=%s AND review_id=%s",
                (goal_id, review_id),
            ),
            "Review goal",
        )
        if previous["version"] != payload.version:
            raise HTTPException(409, "Goal version changed")
        if previous["state"] not in {"active", "in_progress"}:
            raise HTTPException(409, "This goal is closed")
        state = payload.state or "active"
        progress = previous["progress"] if payload.progress is None else payload.progress
        if state == "completed" and progress != 100:
            raise HTTPException(422, "Completed goals require 100 percent progress")
        if state == "cancelled" and not payload.note:
            raise HTTPException(422, "A reason is required to cancel a goal")
        goal = row(
            conn,
            """UPDATE review.goals SET state=%s,progress=%s,version=version+1,updated_at=now()
               WHERE id=%s RETURNING *""",
            (state, progress, goal_id),
        )
        audit(conn, actor, "review_goal", "updated", goal, previous, reason=payload.note)
        return _record_goal(conn, actor, goal, payload.note)

    return secured(request, "review.read", update)
