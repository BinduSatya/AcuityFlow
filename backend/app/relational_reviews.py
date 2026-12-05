"""Native review templates, assignments, submissions, and publication revisions."""

from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field

from .relational_review_rubric import (
    Question,
    ReviewSubmission,
    ScoringPolicy,
    publication_scores,
    template_definition,
    validate_review_submission,
)
from .relational_review_support import publication_evidence, publication_goals, submission_evidence
from .relational_work import Name, Version, audit, required, row, rows, secured
from .review_mail import (
    enqueue_cycle_emails,
    enqueue_feedback_assignment_email,
    enqueue_publication_email,
)

router = APIRouter(prefix="/api/v2")
Stage = Literal["self", "feedback", "formal"]
STAGES = ("self", "feedback", "formal")
REVIEW_SOURCE = """
    FROM review.reviews r
    JOIN review.review_cycles c ON c.id=r.cycle_id
    JOIN review.review_templates t ON t.id=c.template_id
    JOIN people.users employee ON employee.id=r.employee_id
    LEFT JOIN review.review_submissions pub ON pub.id=r.publication_id
"""
REVIEW_COLUMNS = """
    r.*, c.name AS cycle_name, c.kind, c.deadline, c.period_start, c.period_end,
    c.self_deadline AS cycle_self_deadline, c.feedback_deadline AS cycle_feedback_deadline,
    c.formal_deadline AS cycle_formal_deadline, t.name AS template_name,
    t.revision AS template_revision, t.id AS template_id,
    employee.display_name AS employee_name, pub.answers->>'formal_submission_id' AS published_formal_id,
    transaction_timestamp() AS as_of
"""
# These checks mirror native authentication's tenant, role, permission and effective date rules.
ACTOR_CAPABILITIES = """
    SELECT p.code FROM people.user_roles ur
    JOIN people.roles role ON role.id=ur.role_id
    JOIN people.role_permissions rp ON rp.role_id=role.id
    JOIN people.permissions p ON p.id=rp.permission_id
    WHERE ur.user_id=u.id AND role.organisation_id=u.organisation_id AND role.is_active
      AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> transaction_timestamp()
"""
MANAGER_ELIGIBLE = (
    """
    u.status='active' AND EXISTS (
      SELECT 1 FROM people.user_roles ur
      JOIN people.roles role ON role.id=ur.role_id
      WHERE ur.user_id=u.id AND role.organisation_id=u.organisation_id AND role.is_active
        AND role.code='MANAGER'
        AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> transaction_timestamp()
    ) AND 'review.feedback' IN ("""
    + ACTOR_CAPABILITIES
    + """)
    AND NOT EXISTS (
      SELECT 1 FROM people.user_roles ur
      JOIN people.roles role ON role.id=ur.role_id
      WHERE ur.user_id=u.id AND role.organisation_id=u.organisation_id AND role.is_active
        AND role.code='ADMIN'
        AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> transaction_timestamp()
    )
"""
)


class TemplateApplicability(BaseModel):
    """Populations a template applies to; empty lists mean every eligible employee."""

    department_ids: list[UUID] = Field(default_factory=list, max_length=50)
    designation_ids: list[UUID] = Field(default_factory=list, max_length=50)


class TemplateCreate(BaseModel):
    name: Name
    questions: list[Question] = Field(min_length=1, max_length=50)
    scoring: ScoringPolicy = Field(default_factory=ScoringPolicy)
    applicability: TemplateApplicability = Field(default_factory=TemplateApplicability)
    previous_id: UUID | None = None


class CycleCreate(BaseModel):
    kind: Literal["monthly", "semiannual"]
    name: Name
    period_start: date
    period_end: date
    deadline: AwareDatetime
    self_deadline: AwareDatetime | None = None
    feedback_deadline: AwareDatetime | None = None
    formal_deadline: AwareDatetime | None = None
    template_id: UUID
    employee_ids: list[UUID] = Field(min_length=1, max_length=300)


class Submission(ReviewSubmission):
    draft: bool = False
    version: Version | None = None


class PublishReview(BaseModel):
    version: Version
    formal_submission_id: UUID
    rationale: Name


class AcknowledgePublication(BaseModel):
    publication_id: UUID


class WorkflowChange(BaseModel):
    version: Version
    action: Literal[
        "extend",
        "waive_self",
        "waive_feedback",
        "assign_reviewer",
        "return_self",
        "return_feedback",
    ]
    reason: Name
    stage: Stage | None = None
    deadline: AwareDatetime | None = None
    submission_id: UUID | None = None
    project_id: UUID | None = None
    assignee_id: UUID | None = None


def review_context(conn, review_id, *, lock=False):
    return required(
        row(
            conn,
            f"SELECT {REVIEW_COLUMNS}, t.definition {REVIEW_SOURCE} WHERE r.id=%s"
            + (" FOR UPDATE OF r" if lock else ""),
            (review_id,),
        ),
        "Review",
    )


def stage_deadline(review, stage: Stage):
    return (
        review.get(f"{stage}_deadline")
        or review.get(f"cycle_{stage}_deadline")
        or review["deadline"]
    )


def deadline_passed(conn, review, stage: Stage = "self"):
    return row(
        conn, "SELECT transaction_timestamp() >= %s AS passed", (stage_deadline(review, stage),)
    )["passed"]


def require_review_admin(review, actor):
    if (
        review["organisation_id"] != actor.organisation_id
        or review["admin_id"] != actor.user_id
        or review["employee_id"] == actor.user_id
        or "ADMIN" not in actor.roles
    ):
        raise HTTPException(404, "Review not found")


@router.post("/review-templates", status_code=201)
def create_template(payload: TemplateCreate, request: Request):
    def create(conn, actor):
        definition = template_definition(payload.questions, payload.scoring)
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
        applicability = payload.applicability.model_dump(mode="json")
        units = {
            kind: list(dict.fromkeys(applicability[f"{kind}_ids"]))
            for kind in ("department", "designation")
        }
        for kind, ids in units.items():
            if ids and row(
                conn,
                """SELECT count(*) AS total FROM people.org_units
                   WHERE id=ANY(%s::uuid[]) AND kind=%s AND organisation_id=%s""",
                (ids, kind, actor.organisation_id),
            )["total"] != len(ids):
                raise HTTPException(422, f"Unknown {kind} in template applicability")
        template = row(
            conn,
            """INSERT INTO review.review_templates
              (organisation_id,template_key,revision,name,state,definition,applicability,
               published_at)
              VALUES (%s,%s,%s,%s,'published',%s,%s,now()) RETURNING *""",
            (
                actor.organisation_id,
                template_key,
                revision,
                payload.name,
                Jsonb(definition),
                Jsonb({f"{kind}_ids": ids for kind, ids in units.items()}),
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
        deadlines = [getattr(payload, f"{stage}_deadline") or payload.deadline for stage in STAGES]
        as_of = row(conn, "SELECT transaction_timestamp() AS timestamp", ())["timestamp"]
        if (
            payload.period_start > payload.period_end
            or payload.deadline.date() < payload.period_end
            or any(
                deadline.date() < payload.period_end or deadline <= as_of for deadline in deadlines
            )
        ):
            raise HTTPException(
                422, "Review deadlines must be future dates on or after the period end"
            )
        if deadlines[2] < max(deadlines[0], deadlines[1]):
            raise HTTPException(
                422, "The formal deadline must follow the self and feedback deadlines"
            )
        employees = list(dict.fromkeys(payload.employee_ids))
        if actor.user_id in employees:
            raise HTTPException(422, "An Admin cannot be assigned their own formal review")
        eligible = row(
            conn,
            f"""SELECT count(*) AS total FROM people.users u
            WHERE u.id=ANY(%s) AND u.status='active' AND u.organisation_id=%s
              AND 'review.self' IN ({ACTOR_CAPABILITIES})""",
            (employees, actor.organisation_id),
        )
        if len(employees) != eligible["total"]:
            raise HTTPException(
                422, "Every review employee must be active and eligible for self-review"
            )
        template = required(
            row(
                conn,
                "SELECT id,applicability FROM review.review_templates WHERE id=%s AND state='published' AND organisation_id=%s",
                (payload.template_id, actor.organisation_id),
            ),
            "Template",
        )
        # Record the eligibility basis used for this cycle; Admins may still adjust the list.
        from .relational_review_workspace import eligible_employees

        rules = template["applicability"] or {}
        matching = {
            person["user_id"]
            for person in eligible_employees(
                conn, actor, rules, payload.period_start, payload.period_end
            )
        }
        eligibility = {
            "rules": rules,
            "employee_ids": employees,
            "outside_rules": [employee for employee in employees if employee not in matching],
        }
        cycle = row(
            conn,
            """INSERT INTO review.review_cycles
              (organisation_id,kind,name,period_start,period_end,deadline,template_id,state,created_by,
               self_deadline,feedback_deadline,formal_deadline)
              VALUES (%s,%s,%s,%s,%s,%s,%s,'active',%s,%s,%s,%s) RETURNING *""",
            (
                actor.organisation_id,
                payload.kind,
                payload.name,
                payload.period_start,
                payload.period_end,
                payload.deadline,
                payload.template_id,
                actor.user_id,
                payload.self_deadline,
                payload.feedback_deadline,
                payload.formal_deadline,
            ),
        )
        conn.execute(
            """INSERT INTO review.reviews (organisation_id,cycle_id,employee_id,admin_id,state)
               SELECT %s,%s,unnest(%s::uuid[]),%s,'draft'""",
            (actor.organisation_id, cycle["id"], employees, actor.user_id),
        )
        conn.execute(
            f"""INSERT INTO review.review_submissions
               (review_id,kind,project_id,assignee_id,state,revision,period_start,period_end,deadline)
               SELECT DISTINCT r.id,'feedback',p.id,m.user_id,'draft',1,c.period_start,c.period_end,
                               coalesce(c.feedback_deadline,c.deadline)
               FROM review.reviews r
               JOIN review.review_cycles c ON c.id=r.cycle_id
               JOIN people.memberships e ON e.user_id=r.employee_id AND e.project_id IS NOT NULL
               JOIN people.projects p ON p.id=e.project_id AND p.organisation_id=r.organisation_id
               JOIN people.memberships m ON m.project_id=p.id AND m.role='manager'
                 AND m.user_id<>r.employee_id
                 AND tstzrange(m.valid_from,m.valid_to,'[)') && tstzrange(e.valid_from,e.valid_to,'[)')
               JOIN people.users u ON u.id=m.user_id AND u.organisation_id=r.organisation_id
               WHERE r.cycle_id=%s AND {MANAGER_ELIGIBLE}
                 AND (tstzrange(m.valid_from,m.valid_to,'[)') * tstzrange(e.valid_from,e.valid_to,'[)'))
                   && tstzrange(c.period_start::timestamp AT TIME ZONE p.timezone,
                                (c.period_end+1)::timestamp AT TIME ZONE p.timezone,'[)')""",
            (cycle["id"],),
        )
        enqueue_cycle_emails(conn, request.app.state.settings, cycle)
        audit(conn, actor, "review_cycle", "created", {**cycle, "eligibility": eligibility})
        return cycle

    return secured(request, "review.formal", create, role="ADMIN", people=True)


def review_submissions(conn, review_ids):
    return rows(
        conn,
        """SELECT f.id, f.review_id, f.kind, f.project_id, f.assignee_id, f.state, f.revision,
                  f.author_id, f.parent_id, f.deadline, f.version
           FROM review.review_submissions f WHERE f.review_id=ANY(%s)
             AND f.kind IN ('feedback','self','formal','ack')
             AND f.state NOT IN ('superseded')
           ORDER BY f.revision DESC,f.id""",
        (review_ids,),
    )


def review_progress(review, submissions, actor):
    admin = review["admin_id"] == actor.user_id and "ADMIN" in actor.roles
    employee = review["employee_id"] == actor.user_id
    feedback = [item for item in submissions if item["kind"] == "feedback"]
    self_response = next((item for item in submissions if item["kind"] == "self"), None)
    formal = next((item for item in submissions if item["kind"] == "formal"), None)
    acknowledgments = [item["parent_id"] for item in submissions if item["kind"] == "ack"]
    self_status = (
        "waived"
        if review["self_waived_reason"]
        else (self_response["state"] if self_response else "missing")
    )
    missing = not feedback and not review["feedback_waived_reason"]
    pending = [item for item in feedback if item["state"] == "draft"]
    ready = (
        not missing
        and not pending
        and self_status in {"submitted", "waived"}
        and formal is not None
        and formal["state"] == "submitted"
    )
    deadlines = {stage: stage_deadline(review, stage) for stage in STAGES}
    overdue = {
        "self": self_status not in {"submitted", "waived"} and review["as_of"] >= deadlines["self"],
        "feedback": (missing and review["as_of"] >= deadlines["feedback"])
        or any(review["as_of"] >= (item["deadline"] or deadlines["feedback"]) for item in pending),
        "formal": not ready and review["as_of"] >= deadlines["formal"],
    }
    if not admin and not employee:
        own_pending = [item for item in pending if item["assignee_id"] == actor.user_id]
        stage = "feedback" if own_pending and not review["publication_id"] else "completed"
        is_overdue = stage == "feedback" and any(
            review["as_of"] >= (item["deadline"] or deadlines["feedback"]) for item in own_pending
        )
    elif review["publication_id"]:
        stage = "completed" if review["publication_id"] in acknowledgments else "acknowledgment"
        is_overdue = False
    elif self_status not in {"submitted", "waived"}:
        stage = "self"
        is_overdue = any(overdue.values()) if admin else overdue["self"]
    elif missing or pending:
        stage = "feedback"
        is_overdue = any(overdue.values()) if admin else False
    else:
        stage = "formal"
        is_overdue = overdue["formal"] if admin else False
    result = {
        **{
            key: review[key]
            for key in (
                "id",
                "employee_id",
                "employee_name",
                "state",
                "version",
                "cycle_id",
                "kind",
                "period_start",
                "period_end",
                "deadline",
            )
        },
        "name": review["cycle_name"],
        "stage": stage,
        "overdue": is_overdue,
        **{f"{kind}_deadline": value for kind, value in deadlines.items()},
        "is_review_admin": admin,
        "publication_id": review["publication_id"] if (admin or employee) else None,
    }
    if admin or employee:
        result.update(
            self_status=self_status,
            feedback_pending=len(pending),
            feedback_total=len(feedback),
            missing_reviewer=missing,
            acknowledged_publication_ids=acknowledgments,
            can_publish=bool(
                admin
                and "review.publish" in actor.permissions
                and formal
                and formal["state"] == "submitted"
                and (
                    str(formal["id"]) != review["published_formal_id"]
                    if review["publication_id"]
                    else ready
                )
            ),
        )
    if admin:
        result.update(
            self_waived_reason=review["self_waived_reason"],
            feedback_waived=bool(review["feedback_waived_reason"]),
            feedback_waived_reason=review["feedback_waived_reason"],
        )
    return result


def visible_review_progress(
    conn,
    actor,
    *,
    limit: int | None,
    offset: int = 0,
    kind: str | None = None,
    period_start: date | None = None,
    period_stop: date | None = None,
    own: bool = False,
):
    feedback_access = "review.feedback" in actor.permissions and bool(
        {"MANAGER", "ADMIN"}.intersection(actor.roles)
    )
    reviews = rows(
        conn,
        f"""SELECT {REVIEW_COLUMNS} {REVIEW_SOURCE}
                WHERE c.organisation_id=%s AND ((%s AND r.admin_id=%s) OR r.employee_id=%s OR (%s AND EXISTS
                  (SELECT 1 FROM review.review_submissions f WHERE f.review_id=r.id
                   AND f.kind='feedback' AND f.assignee_id=%s)))
                AND c.kind=coalesce(%s, c.kind)
                AND c.period_end >= coalesce(%s, c.period_end)
                AND c.period_end <= coalesce(%s, c.period_end)
                AND (NOT %s OR r.employee_id=%s)
                ORDER BY c.period_end DESC,r.id LIMIT %s OFFSET %s""",
        (
            actor.organisation_id,
            "ADMIN" in actor.roles,
            actor.user_id,
            actor.user_id,
            feedback_access,
            actor.user_id,
            kind,
            period_start,
            period_stop,
            own,
            actor.user_id,
            limit,
            offset,
        ),
    )
    if not reviews:
        return []
    submissions = {review["id"]: [] for review in reviews}
    for item in review_submissions(conn, list(submissions)):
        submissions[item["review_id"]].append(item)
    return [review_progress(review, submissions[review["id"]], actor) for review in reviews]


@router.get("/reviews")
def list_reviews(
    request: Request, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return secured(
        request,
        "review.read",
        lambda conn, actor: visible_review_progress(conn, actor, limit=limit, offset=offset),
    )


@router.get("/reviews/{review_id}")
def get_review(review_id: UUID, request: Request):
    def load(conn, actor):
        review = review_context(conn, review_id)
        if review["organisation_id"] != actor.organisation_id:
            raise HTTPException(404, "Review not found")
        employee = review["employee_id"] == actor.user_id
        admin = review["admin_id"] == actor.user_id and "ADMIN" in actor.roles
        feedback_access = "review.feedback" in actor.permissions and bool(
            {"MANAGER", "ADMIN"}.intersection(actor.roles)
        )
        submissions = rows(
            conn,
            """SELECT f.id,f.kind,f.project_id,f.assignee_id,f.state,f.revision,f.answers,
                      CASE WHEN NOT %s AND f.kind='publication' THEN f.scores - 'individual'
                           ELSE f.scores END AS scores,
                      f.submitted_at,f.deadline,f.rationale,f.version,
                      f.access_scope->'evidence' AS evidence,p.name AS project_name,
                      u.display_name AS assignee_name
               FROM review.review_submissions f
               LEFT JOIN people.projects p ON p.id=f.project_id
               LEFT JOIN people.users u ON u.id=f.assignee_id
               WHERE f.review_id=%s AND f.kind IN ('self','feedback','formal','publication')
                 AND (%s OR (%s AND f.kind='feedback' AND f.assignee_id=%s)
                      OR (%s AND f.kind='self' AND f.author_id=%s)
                      OR (%s AND f.kind='publication' AND f.recipient_id=%s
                          AND f.revision<=(SELECT revision FROM review.review_submissions WHERE id=%s)))
               ORDER BY f.kind,f.revision,f.id""",
            (
                admin,
                review_id,
                admin,
                feedback_access,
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
        view = review_progress(review, review_submissions(conn, [review_id]), actor)
        return {
            **view,
            "definition": review["definition"],
            "template_id": review["template_id"],
            "template_name": review["template_name"],
            "template_revision": review["template_revision"],
            "submissions": submissions,
        }

    return secured(request, "review.read", load)


def latest_submission(conn, review_id, kind):
    return row(
        conn,
        """SELECT * FROM review.review_submissions WHERE review_id=%s AND kind=%s
           AND state<>'superseded' ORDER BY revision DESC,id LIMIT 1""",
        (review_id, kind),
    )


def audit_submission(conn, actor, event, result, *, before=None, reason=None):
    def metadata(value):
        return {k: value[k] for k in ("id", "version", "kind", "state", "review_id", "revision")}

    audit(
        conn,
        actor,
        "review_submission",
        event,
        metadata(result),
        metadata(before) if before else None,
        reason=reason,
    )


def save_submission(conn, review, actor, kind, payload, *, previous=None):
    evidence = submission_evidence(
        conn,
        review,
        actor,
        payload.evidence_ids,
        assignment=previous if kind == "feedback" else None,
    )
    state = "draft" if payload.draft else "submitted"
    if payload.version is not None and (not previous or previous["version"] != payload.version):
        raise HTTPException(409, "Submission version changed")
    if previous and previous["state"] == "draft":
        result = row(
            conn,
            """UPDATE review.review_submissions SET answers=%s,scores=%s,state=%s,
               access_scope=access_scope || %s, author_id=%s,
               submitted_at=CASE WHEN %s='submitted' THEN now() END,
               version=version+1,updated_at=now() WHERE id=%s RETURNING *""",
            (
                Jsonb(payload.answers),
                Jsonb(payload.scores),
                state,
                Jsonb({"evidence": evidence}),
                actor.user_id,
                state,
                previous["id"],
            ),
        )
    else:
        result = row(
            conn,
            """INSERT INTO review.review_submissions
               (review_id,author_id,kind,state,revision,answers,scores,access_scope,submitted_at)
               SELECT %s,%s,%s,%s,coalesce(max(revision),0)+1,%s,%s,%s,
                      CASE WHEN %s='submitted' THEN now() END
               FROM review.review_submissions WHERE review_id=%s AND kind=%s RETURNING *""",
            (
                review["id"],
                actor.user_id,
                kind,
                state,
                Jsonb(payload.answers),
                Jsonb(payload.scores),
                Jsonb({"evidence": evidence}),
                state,
                review["id"],
                kind,
            ),
        )
    audit_submission(
        conn, actor, f"{kind}_{'saved' if payload.draft else 'submitted'}", result, before=previous
    )
    return result


@router.post("/reviews/{review_id}/self", status_code=201)
def submit_self(review_id: UUID, payload: Submission, request: Request):
    def submit(conn, actor):
        review = review_context(conn, review_id, lock=True)
        if (
            review["employee_id"] != actor.user_id
            or review["organisation_id"] != actor.organisation_id
        ):
            raise HTTPException(404, "Review not found")
        if (
            review["state"] != "draft"
            or review["self_waived_reason"]
            or deadline_passed(conn, review)
        ):
            raise HTTPException(409, "The review is closed for self-assessment")
        previous = latest_submission(conn, review_id, "self")
        if previous and previous["state"] == "submitted":
            raise HTTPException(409, "Self-assessment was already submitted")
        validate_review_submission(review["definition"], payload, kind="self", draft=payload.draft)
        return save_submission(conn, review, actor, "self", payload, previous=previous)

    return secured(request, "review.self", submit)


def require_feedback_actor(conn, assignment, actor):
    if "MANAGER" in actor.roles and "ADMIN" not in actor.roles:
        return
    if "ADMIN" in actor.roles and row(
        conn,
        """SELECT m.id FROM people.memberships m JOIN people.projects p ON p.id=%s
           WHERE m.user_id=%s AND m.emergency_handover_id IS NOT NULL
             AND ((m.role='manager' AND m.project_id=p.id)
                  OR (m.role='lead' AND m.unit_id=p.department_id))
             AND tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()""",
        (assignment["project_id"], actor.user_id),
    ):
        return
    raise HTTPException(403, "Manager feedback requires a scoped responsibility")


@router.put("/reviews/{review_id}/feedback/{submission_id}")
def submit_feedback(review_id: UUID, submission_id: UUID, payload: Submission, request: Request):
    def submit(conn, actor):
        review = review_context(conn, review_id, lock=True)
        if review["organisation_id"] != actor.organisation_id:
            raise HTTPException(404, "Review not found")
        assignment = required(
            row(
                conn,
                """SELECT * FROM review.review_submissions
                   WHERE id=%s AND review_id=%s AND kind='feedback' AND assignee_id=%s""",
                (submission_id, review_id, actor.user_id),
            ),
            "Feedback assignment",
        )
        require_feedback_actor(conn, assignment, actor)
        if (
            review["state"] != "draft"
            or assignment["state"] != "draft"
            or review["as_of"] >= (assignment["deadline"] or stage_deadline(review, "feedback"))
        ):
            raise HTTPException(409, "Feedback is closed")
        validate_review_submission(
            review["definition"], payload, kind="feedback", draft=payload.draft
        )
        return save_submission(conn, review, actor, "feedback", payload, previous=assignment)

    return secured(request, "review.feedback", submit)


@router.post("/reviews/{review_id}/formal", status_code=201)
def submit_formal(review_id: UUID, payload: Submission, request: Request):
    def submit(conn, actor):
        review = review_context(conn, review_id, lock=True)
        require_review_admin(review, actor)
        validate_review_submission(
            review["definition"], payload, kind="formal", draft=payload.draft
        )
        return save_submission(
            conn,
            review,
            actor,
            "formal",
            payload,
            previous=latest_submission(conn, review_id, "formal"),
        )

    return secured(request, "review.formal", submit, role="ADMIN")


def eligible_reviewer_options(conn, review):
    return rows(
        conn,
        f"""SELECT DISTINCT p.id AS project_id,p.name AS project_name,
                  u.id AS assignee_id,u.display_name AS assignee_name
           FROM people.memberships e
           JOIN people.projects p ON p.id=e.project_id AND p.organisation_id=%s
           JOIN people.memberships m ON m.project_id=p.id AND m.role='manager'
           JOIN people.users u ON u.id=m.user_id AND u.organisation_id=p.organisation_id
           WHERE e.user_id=%s AND u.id<>e.user_id AND {MANAGER_ELIGIBLE}
             AND tstzrange(e.valid_from,e.valid_to,'[)') &&
                 tstzrange(%s::date::timestamp AT TIME ZONE p.timezone,
                           (%s::date+1)::timestamp AT TIME ZONE p.timezone,'[)')
             AND (
                (tstzrange(m.valid_from,m.valid_to,'[)') * tstzrange(e.valid_from,e.valid_to,'[)'))
                  && tstzrange(%s::date::timestamp AT TIME ZONE p.timezone,
                               (%s::date+1)::timestamp AT TIME ZONE p.timezone,'[)')
                OR tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()
             )
           ORDER BY p.name,u.display_name,p.id,u.id""",
        (
            review["organisation_id"],
            review["employee_id"],
            review["period_start"],
            review["period_end"],
            review["period_start"],
            review["period_end"],
        ),
    )


@router.get("/reviews/{review_id}/reviewer-options")
def reviewer_options(review_id: UUID, request: Request):
    def load(conn, actor):
        review = review_context(conn, review_id)
        require_review_admin(review, actor)
        return eligible_reviewer_options(conn, review)

    return secured(request, "review.formal", load, role="ADMIN")


def feedback_for_workflow(conn, review_id, submission_id, *states):
    if not submission_id:
        raise HTTPException(422, "Select a feedback assignment")
    return required(
        row(
            conn,
            """SELECT * FROM review.review_submissions WHERE review_id=%s AND id=%s
               AND kind='feedback' AND state=ANY(%s)""",
            (review_id, submission_id, list(states)),
        ),
        "Feedback assignment",
    )


def set_submission_state(conn, actor, submission, state, reason):
    after = row(
        conn,
        """UPDATE review.review_submissions SET state=%s,rationale=%s,
           updated_at=now(),version=version+1 WHERE id=%s RETURNING *""",
        (state, reason, submission["id"]),
    )
    audit_submission(conn, actor, state, after, before=submission, reason=reason)


def return_submission(conn, actor, review, source, reason):
    set_submission_state(conn, actor, source, "superseded", reason)
    kind = source["kind"]
    after = row(
        conn,
        """INSERT INTO review.review_submissions
           (review_id,kind,parent_id,project_id,author_id,assignee_id,state,revision,
            period_start,period_end,deadline,answers,scores,access_scope,rationale)
           VALUES (%s,%s,%s,%s,%s,%s,'draft',%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            review["id"],
            kind,
            source["id"],
            source["project_id"],
            source["author_id"],
            source["assignee_id"],
            source["revision"] + 1,
            source["period_start"],
            source["period_end"],
            stage_deadline(review, kind),
            Jsonb(source["answers"]),
            Jsonb(source["scores"]),
            Jsonb(source["access_scope"]),
            reason,
        ),
    )
    audit_submission(conn, actor, "returned", after, before=source, reason=reason)
    # A previously saved formal evaluation is stale after returning a required response.
    conn.execute(
        """UPDATE review.review_submissions SET state='superseded',rationale=%s,
           version=version+1,updated_at=now() WHERE review_id=%s AND kind='formal'
           AND state IN ('draft','submitted')""",
        (reason, review["id"]),
    )
    return after


def extend_deadline(conn, review, payload):
    stage, deadline = payload.stage, payload.deadline
    if stage is None or deadline is None or deadline <= review["as_of"]:
        raise HTTPException(422, "Select a stage and a future deadline")
    if deadline <= stage_deadline(review, stage) or deadline.date() < review["period_end"]:
        raise HTTPException(422, "The new deadline must extend the selected stage")
    updates = {f"{stage}_deadline": deadline}
    if stage != "formal" and deadline > stage_deadline(review, "formal"):
        updates["formal_deadline"] = deadline
    if stage == "feedback":
        conn.execute(
            """UPDATE review.review_submissions SET deadline=%s,version=version+1,updated_at=now()
               WHERE review_id=%s AND kind='feedback' AND state='draft' """,
            (deadline, review["id"]),
        )
    return updates


@router.post("/reviews/{review_id}/workflow")
def change_workflow(review_id: UUID, payload: WorkflowChange, request: Request):
    def change(conn, actor):
        review = review_context(conn, review_id, lock=True)
        require_review_admin(review, actor)
        if review["state"] != "draft":
            raise HTTPException(409, "Published reviews cannot reopen earlier stages")
        if review["version"] != payload.version:
            raise HTTPException(409, "Review version changed")
        updates = {}
        notify_assignment = None
        if payload.action == "extend":
            updates = extend_deadline(conn, review, payload)
        elif payload.action == "waive_self":
            current = latest_submission(conn, review_id, "self")
            if review["self_waived_reason"] or (current and current["state"] == "submitted"):
                raise HTTPException(409, "Self-assessment is already resolved")
            updates["self_waived_reason"] = payload.reason
        elif payload.action == "waive_feedback":
            if payload.submission_id:
                assignment = feedback_for_workflow(conn, review_id, payload.submission_id, "draft")
                set_submission_state(conn, actor, assignment, "waived", payload.reason)
            else:
                if (
                    any(
                        item["kind"] == "feedback" for item in review_submissions(conn, [review_id])
                    )
                    or review["feedback_waived_reason"]
                ):
                    raise HTTPException(409, "The review does not have a missing reviewer")
                updates["feedback_waived_reason"] = payload.reason
        elif payload.action == "assign_reviewer":
            if not payload.project_id or not payload.assignee_id:
                raise HTTPException(422, "Select a project and a reviewer")
            if not any(
                option["project_id"] == payload.project_id
                and option["assignee_id"] == payload.assignee_id
                for option in eligible_reviewer_options(conn, review)
            ):
                raise HTTPException(422, "The reviewer is outside the eligible project scope")
            if row(
                conn,
                """SELECT id FROM review.review_submissions WHERE review_id=%s AND kind='feedback'
                   AND project_id=%s AND assignee_id=%s AND state<>'superseded'""",
                (review_id, payload.project_id, payload.assignee_id),
            ):
                raise HTTPException(
                    409, "The reviewer already has a feedback assignment for this project"
                )
            if payload.submission_id:
                assignment = feedback_for_workflow(conn, review_id, payload.submission_id, "draft")
                if assignment["project_id"] != payload.project_id:
                    raise HTTPException(
                        422, "A replacement reviewer must belong to the assignment project"
                    )
                set_submission_state(conn, actor, assignment, "superseded", payload.reason)
            notify_assignment = row(
                conn,
                """INSERT INTO review.review_submissions
                   (review_id,kind,project_id,assignee_id,state,revision,period_start,period_end,
                    deadline,rationale,parent_id)
                   VALUES (%s,'feedback',%s,%s,'draft',1,%s,%s,%s,%s,%s) RETURNING *""",
                (
                    review_id,
                    payload.project_id,
                    payload.assignee_id,
                    review["period_start"],
                    review["period_end"],
                    stage_deadline(review, "feedback"),
                    payload.reason,
                    payload.submission_id,
                ),
            )
            updates["feedback_waived_reason"] = None
            audit_submission(conn, actor, "assigned", notify_assignment, reason=payload.reason)
        elif payload.action == "return_self":
            current = latest_submission(conn, review_id, "self")
            if current and current["state"] == "submitted":
                return_submission(conn, actor, review, current, payload.reason)
            elif not review["self_waived_reason"]:
                raise HTTPException(409, "There is no completed self-assessment to return")
            updates["self_waived_reason"] = None
        else:
            assignment = feedback_for_workflow(
                conn, review_id, payload.submission_id, "submitted", "waived"
            )
            notify_assignment = return_submission(conn, actor, review, assignment, payload.reason)

        # The action branches only populate a fixed whitelist of column names.
        assignments = "".join(f"{key}=%s," for key in updates)
        result = row(
            conn,
            f"""UPDATE review.reviews SET {assignments}version=version+1,updated_at=now()
               WHERE id=%s RETURNING *""",
            (*updates.values(), review_id),
        )
        audit(
            conn,
            actor,
            "review",
            payload.action,
            result,
            {key: review[key] for key in result},
            reason=payload.reason,
        )
        if notify_assignment:
            enqueue_feedback_assignment_email(
                conn, request.app.state.settings, review, notify_assignment
            )
        return {"id": review_id, "version": result["version"]}

    return secured(request, "review.formal", change, role="ADMIN", people=True)


@router.post("/reviews/{review_id}/publications", status_code=201)
def publish(review_id: UUID, payload: PublishReview, request: Request):
    def create(conn, actor):
        review = review_context(conn, review_id, lock=True)
        require_review_admin(review, actor)
        if review["version"] != payload.version:
            raise HTTPException(409, "Review version changed")
        formal = latest_submission(conn, review_id, "formal")
        if not formal or formal["state"] != "submitted":
            raise HTTPException(409, "Submit a formal review before publication")
        if formal["id"] != payload.formal_submission_id or formal["author_id"] != actor.user_id:
            raise HTTPException(409, "Formal review changed. Reload it before publication")
        previous = row(
            conn,
            "SELECT answers,revision FROM review.review_submissions WHERE id=%s",
            (review["publication_id"],),
        )
        if previous and previous["answers"]["formal_submission_id"] == str(formal["id"]):
            raise HTTPException(409, "Submit a new formal review for a correction")
        if not previous:
            progress = review_progress(review, review_submissions(conn, [review_id]), actor)
            if progress["self_status"] not in {"submitted", "waived"}:
                raise HTTPException(409, "Required employee self-assessment is outstanding")
            if progress["missing_reviewer"]:
                raise HTTPException(409, "Assign a manager reviewer or waive the requirement")
            if progress["feedback_pending"]:
                raise HTTPException(409, "Required manager feedback is outstanding")
        scores = publication_scores(conn, review, formal)
        evidence = publication_evidence(conn, review, formal)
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
                        "evidence": evidence,
                        "goals": publication_goals(conn, review),
                    }
                ),
                Jsonb(scores),
            ),
        )
        if evidence:
            conn.execute(
                """INSERT INTO review.review_submissions
                   (review_id,parent_id,evidence_id,kind,state,revision)
                   SELECT %s,%s,unnest(%s::uuid[]),'evidence_link','published',%s""",
                (
                    review_id,
                    publication["id"],
                    list({UUID(item["id"]) for item in evidence}),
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
        audit(conn, actor, "review", "published", updated, reason=payload.rationale)
        return {"review": updated, "publication": publication}

    return secured(request, "review.publish", create, role="ADMIN")


@router.post("/reviews/{review_id}/acknowledgments", status_code=201)
def acknowledge(review_id: UUID, payload: AcknowledgePublication, request: Request):
    def create(conn, actor):
        review = review_context(conn, review_id, lock=True)
        if (
            review["employee_id"] != actor.user_id
            or review["organisation_id"] != actor.organisation_id
            or not review["publication_id"]
        ):
            raise HTTPException(404, "Published review not found")
        previous = row(
            conn,
            """SELECT * FROM review.review_submissions WHERE review_id=%s
               AND parent_id=%s AND kind='ack' AND author_id=%s""",
            (review_id, payload.publication_id, actor.user_id),
        )
        if previous:
            return previous
        if payload.publication_id != review["publication_id"]:
            raise HTTPException(
                409, "A newer review publication is available. Open it to acknowledge"
            )
        result = row(
            conn,
            """INSERT INTO review.review_submissions
               (review_id,parent_id,author_id,kind,state,revision,submitted_at)
               VALUES (%s,%s,%s,'ack','submitted',1,now()) RETURNING *""",
            (review_id, payload.publication_id, actor.user_id),
        )
        audit_submission(conn, actor, "acknowledged", result)
        return result

    return secured(request, "review.read", create)
