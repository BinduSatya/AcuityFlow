"""Native review templates, assignments, submissions, and publication revisions."""

from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field

from .relational_work import Code, Name, Version, audit, required, row, rows, secured
from .review_mail import enqueue_cycle_emails, enqueue_publication_email

router = APIRouter(prefix="/api/v2")


class Question(BaseModel):
    code: Code
    prompt: Name
    required: bool = True
    scored: bool = False
    weight: int = Field(default=1, ge=1, le=100)


class TemplateCreate(BaseModel):
    name: Name
    questions: list[Question] = Field(min_length=1, max_length=50)
    previous_id: UUID | None = None


class CycleCreate(BaseModel):
    kind: Literal["monthly", "semiannual"]
    name: Name
    period_start: date
    period_end: date
    deadline: AwareDatetime
    template_id: UUID
    employee_ids: list[UUID] = Field(min_length=1, max_length=300)


class Submission(BaseModel):
    answers: dict[Code, str] = Field(default_factory=dict, max_length=50)
    scores: dict[Code, int] = Field(default_factory=dict, max_length=50)


class PublishReview(BaseModel):
    version: Version
    rationale: Name


def review_context(conn, review_id, *, lock=False):
    return required(
        row(
            conn,
            """SELECT r.*,c.deadline,c.period_start,c.period_end,t.definition FROM review.reviews r
               JOIN review.review_cycles c ON c.id=r.cycle_id
               JOIN review.review_templates t ON t.id=c.template_id WHERE r.id=%s"""
            + (" FOR UPDATE OF r" if lock else ""),
            (review_id,),
        ),
        "Review",
    )


@router.post("/review-templates", status_code=201)
def create_template(payload: TemplateCreate, request: Request):
    def create(conn, actor):
        if len({question.code for question in payload.questions}) != len(payload.questions):
            raise HTTPException(422, "Question codes must be unique")
        template_key, revision = uuid4(), 1
        if payload.previous_id:
            previous = required(
                row(
                    conn,
                    "SELECT * FROM review.review_templates WHERE id=%s AND organisation_id=%s",
                    (payload.previous_id, actor.organisation_id),
                ),
                "Template",
            )
            template_key = previous["template_key"]
            latest = row(
                conn,
                "SELECT max(revision) AS revision FROM review.review_templates WHERE organisation_id=%s AND template_key=%s",
                (actor.organisation_id, template_key),
            )["revision"]
            if previous["revision"] != latest:
                raise HTTPException(409, "Template revision changed")
            revision = latest + 1
        template = row(
            conn,
            """INSERT INTO review.review_templates
              (organisation_id,template_key,revision,name,state,definition,published_at)
              VALUES (%s,%s,%s,%s,'published',%s,now()) RETURNING *""",
            (
                actor.organisation_id,
                template_key,
                revision,
                payload.name,
                Jsonb({"questions": [question.model_dump() for question in payload.questions]}),
            ),
        )
        audit(conn, actor, "review_template", "published", template)
        return template

    return secured(request, "review.formal", create, role="ADMIN")


@router.get("/review-templates")
def list_templates(
    request: Request, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return secured(
        request,
        "review.formal",
        lambda conn, actor: rows(
            conn,
            "SELECT * FROM review.review_templates WHERE organisation_id=%s ORDER BY created_at DESC,id LIMIT %s OFFSET %s",
            (actor.organisation_id, limit, offset),
        ),
        role="ADMIN",
    )


@router.post("/review-cycles", status_code=201)
def create_cycle(payload: CycleCreate, request: Request):
    def create(conn, actor):
        if (
            payload.period_start > payload.period_end
            or payload.deadline.date() < payload.period_end
        ):
            raise HTTPException(422, "Invalid review period or deadline")
        employees = list(dict.fromkeys(payload.employee_ids))
        if actor.user_id in employees:
            raise HTTPException(422, "An Admin cannot be assigned their own formal review")
        if (
            len(employees)
            != row(
                conn,
                "SELECT count(*) AS total FROM people.users WHERE id=ANY(%s) AND status='active' AND organisation_id=%s",
                (employees, actor.organisation_id),
            )["total"]
        ):
            raise HTTPException(422, "Every review employee must be active")
        required(
            row(
                conn,
                "SELECT id FROM review.review_templates WHERE id=%s AND state='published' AND organisation_id=%s",
                (payload.template_id, actor.organisation_id),
            ),
            "Template",
        )
        cycle = row(
            conn,
            """INSERT INTO review.review_cycles
              (organisation_id,kind,name,period_start,period_end,deadline,template_id,state,created_by)
              VALUES (%s,%s,%s,%s,%s,%s,%s,'active',%s) RETURNING *""",
            (
                actor.organisation_id,
                payload.kind,
                payload.name,
                payload.period_start,
                payload.period_end,
                payload.deadline,
                payload.template_id,
                actor.user_id,
            ),
        )
        conn.execute(
            """INSERT INTO review.reviews (organisation_id,cycle_id,employee_id,admin_id,state)
               SELECT %s,%s,unnest(%s::uuid[]),%s,'draft'""",
            (actor.organisation_id, cycle["id"], employees, actor.user_id),
        )
        # Use overlapping historical assignment intervals and each project's local review period.
        conn.execute(
            """INSERT INTO review.review_submissions
               (review_id,kind,project_id,assignee_id,state,revision,period_start,period_end,deadline)
               SELECT DISTINCT r.id,'feedback',p.id,m.user_id,'draft',1,%s,%s,%s
               FROM review.reviews r
               JOIN people.memberships e ON e.user_id=r.employee_id AND e.project_id IS NOT NULL
               JOIN people.projects p ON p.id=e.project_id
               JOIN people.memberships m ON m.project_id=p.id AND m.role='manager'
                 AND m.user_id<>r.employee_id
                 AND tstzrange(m.valid_from,m.valid_to,'[)') && tstzrange(e.valid_from,e.valid_to,'[)')
               WHERE r.cycle_id=%s AND
                 (tstzrange(m.valid_from,m.valid_to,'[)') * tstzrange(e.valid_from,e.valid_to,'[)'))
                   && tstzrange(%s::timestamp AT TIME ZONE p.timezone,
                                (%s::date+1)::timestamp AT TIME ZONE p.timezone,'[)')""",
            (
                payload.period_start,
                payload.period_end,
                payload.deadline,
                cycle["id"],
                payload.period_start,
                payload.period_end,
            ),
        )
        enqueue_cycle_emails(conn, request.app.state.settings, cycle)
        audit(conn, actor, "review_cycle", "created", cycle)
        return cycle

    return secured(request, "review.formal", create, role="ADMIN", people=True)


@router.get("/reviews")
def list_reviews(
    request: Request, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return secured(
        request,
        "review.read",
        lambda conn, actor: rows(
            conn,
            """SELECT r.id, r.employee_id, r.state, r.version, r.cycle_id,
                c.name, c.kind, c.period_start, c.period_end, c.deadline
                FROM review.reviews r JOIN review.review_cycles c ON c.id=r.cycle_id
                WHERE c.organisation_id=%s AND ((%s AND r.admin_id=%s) OR r.employee_id=%s OR EXISTS
                  (SELECT 1 FROM review.review_submissions f WHERE f.review_id=r.id
                   AND f.kind='feedback' AND f.assignee_id=%s)
                )
                ORDER BY c.period_end DESC,r.id LIMIT %s OFFSET %s""",
            (
                actor.organisation_id,
                "ADMIN" in actor.roles,
                actor.user_id,
                actor.user_id,
                actor.user_id,
                limit,
                offset,
            ),
        ),
    )


@router.get("/reviews/{review_id}")
def get_review(review_id: UUID, request: Request):
    def load(conn, actor):
        review = review_context(conn, review_id)
        employee = review["employee_id"] == actor.user_id
        admin = review["admin_id"] == actor.user_id and "ADMIN" in actor.roles
        submissions = rows(
            conn,
            """SELECT id,kind,project_id,assignee_id,state,revision,answers,scores,submitted_at
                   FROM review.review_submissions WHERE review_id=%s
                     AND (%s OR (kind='feedback' AND assignee_id=%s)
                        OR (%s AND kind='self' AND author_id=%s)
                        OR (%s AND kind='publication' AND recipient_id=%s
                            AND revision<=(SELECT revision FROM review.review_submissions WHERE id=%s)))
                   ORDER BY kind,revision,id""",
            (
                review_id,
                admin,
                actor.user_id,
                employee,
                actor.user_id,
                employee,
                actor.user_id,
                review["publication_id"],
            ),
        )
        if not admin and not employee and not submissions:
            raise HTTPException(404, "Review not found")
        result = {
            key: review[key]
            for key in ["id", "state", "version", "deadline", "definition", "employee_id"]
        }
        return {**result, "submissions": submissions}

    return secured(request, "review.read", load)


def deadline_passed(conn, review):
    return row(conn, "SELECT transaction_timestamp() > %s AS passed", (review["deadline"],))[
        "passed"
    ]


def validate_submission(definition, payload, *, scored, formal=False):
    questions = {item["code"]: item for item in definition["questions"]}
    if (payload.answers.keys() | payload.scores.keys()) - questions.keys():
        raise HTTPException(422, "Unknown review question")
    for code, question in questions.items():
        answer = payload.answers.get(code, "").strip()
        if len(answer) > 12000 or (question["required"] and not answer):
            raise HTTPException(422, f"Review answer required or too long for {code}")
        score = payload.scores.get(code)
        if score is not None and (not scored or not question["scored"] or not 0 <= score <= 5):
            raise HTTPException(422, f"Invalid score for {code}")
        if formal and question["required"] and question["scored"] and score is None:
            raise HTTPException(422, f"Required score missing for {code}")


def insert_submission(conn, review, actor, kind, payload):
    revision = row(
        conn,
        """SELECT coalesce(max(revision),0)+1 AS next
        FROM review.review_submissions WHERE review_id=%s AND kind=%s""",
        (review["id"], kind),
    )["next"]
    result = row(
        conn,
        """INSERT INTO review.review_submissions
            (review_id,author_id,kind,state,revision,answers,scores,submitted_at)
            VALUES (%s,%s,%s,'submitted',%s,%s,%s,now()) RETURNING *""",
        (
            review["id"],
            actor.user_id,
            kind,
            revision,
            Jsonb(payload.answers),
            Jsonb(payload.scores),
        ),
    )
    audit(conn, actor, "review_submission", kind + "_submitted", result)
    return result


@router.post("/reviews/{review_id}/self", status_code=201)
def submit_self(review_id: UUID, payload: Submission, request: Request):
    def submit(conn, actor):
        review = review_context(conn, review_id, lock=True)
        if review["employee_id"] != actor.user_id:
            raise HTTPException(404, "Review not found")
        if review["state"] != "draft" or deadline_passed(conn, review):
            raise HTTPException(409, "The review is closed")
        validate_submission(review["definition"], payload, scored=False)
        return insert_submission(conn, review, actor, "self", payload)

    return secured(request, "review.self", submit)


@router.put("/reviews/{review_id}/feedback/{submission_id}")
def submit_feedback(review_id: UUID, submission_id: UUID, payload: Submission, request: Request):
    def submit(conn, actor):
        review = review_context(conn, review_id, lock=True)
        assignment = required(
            row(
                conn,
                """SELECT * FROM review.review_submissions
                WHERE id=%s AND review_id=%s AND kind='feedback' AND assignee_id=%s""",
                (submission_id, review_id, actor.user_id),
            ),
            "Feedback assignment",
        )
        if "MANAGER" not in actor.roles or "ADMIN" in actor.roles:
            emergency = "ADMIN" in actor.roles and row(
                conn,
                """
                SELECT m.id FROM people.memberships m JOIN people.projects p ON p.id=%s
                WHERE m.user_id=%s AND m.emergency_handover_id IS NOT NULL
                  AND ((m.role='manager' AND m.project_id=p.id)
                       OR (m.role='lead' AND m.unit_id=p.department_id))
                  AND tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()
            """,
                (assignment["project_id"], actor.user_id),
            )
            if not emergency:
                raise HTTPException(403, "Manager feedback requires a scoped responsibility")
        if (
            review["state"] != "draft"
            or assignment["state"] != "draft"
            or deadline_passed(conn, review)
        ):
            raise HTTPException(409, "Feedback is closed")
        validate_submission(review["definition"], payload, scored=False)
        result = row(
            conn,
            """UPDATE review.review_submissions SET answers=%s,scores=%s,
            state='submitted',submitted_at=now(),version=version+1,updated_at=now()
            WHERE id=%s RETURNING *""",
            (Jsonb(payload.answers), Jsonb(payload.scores), submission_id),
        )
        audit(conn, actor, "review_submission", "feedback_submitted", result, assignment)
        return result

    return secured(request, "review.feedback", submit)


def require_review_admin(review, actor):
    if review["admin_id"] != actor.user_id or review["employee_id"] == actor.user_id:
        raise HTTPException(404, "Review not found")


@router.post("/reviews/{review_id}/formal", status_code=201)
def submit_formal(review_id: UUID, payload: Submission, request: Request):
    def submit(conn, actor):
        review = review_context(conn, review_id, lock=True)
        require_review_admin(review, actor)
        validate_submission(review["definition"], payload, scored=True, formal=True)
        return insert_submission(conn, review, actor, "formal", payload)

    return secured(request, "review.formal", submit, role="ADMIN")


@router.post("/reviews/{review_id}/publications", status_code=201)
def publish(review_id: UUID, payload: PublishReview, request: Request):
    def create(conn, actor):
        review = review_context(conn, review_id, lock=True)
        require_review_admin(review, actor)
        if review["version"] != payload.version:
            raise HTTPException(409, "Review version changed")
        formal = row(
            conn,
            """SELECT * FROM review.review_submissions
            WHERE review_id=%s AND kind='formal' AND state='submitted' AND author_id=%s
            ORDER BY revision DESC LIMIT 1""",
            (review_id, actor.user_id),
        )
        if not formal:
            raise HTTPException(409, "Submit a formal review before publication")
        previous = row(
            conn,
            "SELECT answers,revision FROM review.review_submissions WHERE id=%s",
            (review["publication_id"],),
        )
        if previous and previous["answers"]["formal_submission_id"] == str(formal["id"]):
            raise HTTPException(409, "Submit a new formal review for a correction")
        if row(
            conn,
            """SELECT id FROM review.review_submissions
                   WHERE review_id=%s AND kind='feedback' AND state='draft' LIMIT 1""",
            (review_id,),
        ):
            raise HTTPException(409, "Required manager feedback is outstanding")
        total_weight = 0
        weighted_score = 0
        for question in review["definition"]["questions"]:
            score = formal["scores"].get(question["code"])
            if score is not None:
                weighted_score += score * question["weight"]
                total_weight += question["weight"]
        evidence = rows(
            conn,
            """
            SELECT id,source_revision,content FROM intelligence.evidence
            WHERE employee_id=%s AND source_kind='work_entry'
               AND (content->>'business_date') BETWEEN %s AND %s
            ORDER BY occurred_at,id
        """,
            (
                review["employee_id"],
                review["period_start"].isoformat(),
                review["period_end"].isoformat(),
            ),
        )
        publication = row(
            conn,
            """INSERT INTO review.review_submissions
            (review_id,kind,state,revision,submitted_at,author_id,recipient_id,rationale,answers,scores)
            VALUES (%s,'publication','published',%s,now(),%s,%s,%s,%s,%s) RETURNING *""",
            (
                review_id,
                previous["revision"] + 1 if previous else 1,
                actor.user_id,
                review["employee_id"],
                payload.rationale,
                Jsonb(
                    {
                        "answers": formal["answers"],
                        "rationale": payload.rationale,
                        "formal_submission_id": str(formal["id"]),
                        "recipient_id": str(review["employee_id"]),
                        "evidence": [
                            {"id": str(item["id"]), "revision": item["source_revision"]}
                            for item in evidence
                        ],
                    }
                ),
                Jsonb(
                    {
                        "questions": formal["scores"],
                        "weighted_score": weighted_score / total_weight if total_weight else None,
                    }
                ),
            ),
        )
        if evidence:
            conn.execute(
                """INSERT INTO review.review_submissions
                (review_id,parent_id,evidence_id,kind,state,revision)
                SELECT %s,%s,unnest(%s::uuid[]),'evidence_link','published',%s
            """,
                (
                    review_id,
                    publication["id"],
                    [item["id"] for item in evidence],
                    publication["revision"],
                ),
            )
        updated = row(
            conn,
            """UPDATE review.reviews SET publication_id=%s,state='published',
            updated_at=now(),version=version+1 WHERE id=%s RETURNING *""",
            (publication["id"], review_id),
        )
        enqueue_publication_email(conn, request.app.state.settings, review, publication)
        audit(conn, actor, "review", "published", updated)
        return {"review": updated, "publication": publication}

    return secured(request, "review.publish", create, role="ADMIN")


@router.post("/reviews/{review_id}/acknowledgments", status_code=201)
def acknowledge(review_id: UUID, request: Request):
    def create(conn, actor):
        review = review_context(conn, review_id, lock=True)
        if review["employee_id"] != actor.user_id or not review["publication_id"]:
            raise HTTPException(404, "Published review not found")
        previous = row(
            conn,
            """SELECT * FROM review.review_submissions WHERE review_id=%s
            AND parent_id=%s AND kind='ack' AND author_id=%s""",
            (review_id, review["publication_id"], actor.user_id),
        )
        if previous:
            return previous
        result = row(
            conn,
            """INSERT INTO review.review_submissions
            (review_id,parent_id,author_id,kind,state,revision,submitted_at)
            VALUES (%s,%s,%s,'ack','submitted',1,now()) RETURNING *""",
            (review_id, review["publication_id"], actor.user_id),
        )
        audit(conn, actor, "review_submission", "acknowledged", result)
        return result

    return secured(request, "review.read", create)
