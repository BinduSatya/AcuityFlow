"""Project scope, transactional audit, and the native PostgreSQL work API."""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from psycopg import Connection, errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from .native_sprint_snapshots import capacity_after_approved_leave, lock_snapshot
from .relational_identity import NativeActor, lock_people, require_actor
from .relational_identity_routes import SESSION_COOKIE, native_credentials, native_pool

router = APIRouter(prefix="/api/v2")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,32}$")]
Version = Annotated[int, Field(ge=1)]


class UnitCreate(BaseModel):
    kind: Literal["department", "team", "designation"]
    code: Code
    name: Name
    parent_id: UUID | None = None


class DepartmentAssignment(BaseModel):
    department_id: UUID
    user_id: UUID
    effective_at: AwareDatetime | None = None


class ProjectCreate(BaseModel):
    department_id: UUID
    manager_id: UUID
    code: Code
    name: Name
    timezone: str = Field(max_length=80)


class ProjectMember(BaseModel):
    user_id: UUID
    effective_at: AwareDatetime | None = None


class SprintCreate(BaseModel):
    name: Name
    start_date: date
    end_date: date


class SprintTransition(BaseModel):
    state: Literal["active", "closed"]
    version: Version


WorkStatus = Literal["open", "in_progress", "blocked", "done", "cancelled"]


class ItemCreate(BaseModel):
    kind: Literal["ticket", "action"] = "ticket"
    title: Name
    description: str | None = Field(default=None, max_length=16000)
    due_date: date | None = None


class ItemUpdate(BaseModel):
    version: Version
    title: Name
    status: WorkStatus
    description: str | None = Field(default=None, max_length=16000)
    due_date: date | None = None


class ItemComment(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class ItemAssignment(BaseModel):
    user_id: UUID


class ItemLink(BaseModel):
    related_id: UUID
    kind: Literal["depends_on", "relates_to"]


class SprintItemCreate(BaseModel):
    item_id: UUID
    initial_minutes: int = Field(ge=0, le=600000)


class WorkEntryCreate(BaseModel):
    kind: Literal["worklog", "checkin", "leave", "allocation"]
    business_date: date
    project_id: UUID | None = None
    sprint_id: UUID | None = None
    item_id: UUID | None = None
    minutes: int | None = Field(default=None, ge=0, le=1440)
    notes: str | None = Field(default=None, max_length=8000)


class RetroAction(BaseModel):
    title: Name


class RetroCreate(BaseModel):
    observations: list[Name] = Field(default_factory=list, max_length=25)
    actions: list[RetroAction] = Field(default_factory=list, max_length=25)


class WorkEntryDecision(BaseModel):
    state: Literal["approved", "rejected"]
    version: Version


class WorkEntryCancel(BaseModel):
    version: Version


def rows(conn: Connection, sql: str, args: tuple = ()) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, args).fetchall()


def row(conn: Connection, sql: str, args: tuple = ()) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, args).fetchone()


def required(value: dict | None, label: str) -> dict:
    if value is None:
        raise HTTPException(404, f"{label} not found")
    return value


def audit(conn, actor, kind, event, after, before=None, *, reason=None) -> None:
    conn.execute(
        """INSERT INTO ops.history
           (entity_kind, entity_id, entity_revision, event_type, actor_id, occurred_at,
            reason, before_data, after_data)
           VALUES (%s, %s, %s, %s, %s, transaction_timestamp(), %s, %s, %s)""",
        (
            kind,
            after["id"],
            after["version"],
            event,
            actor.user_id,
            reason,
            Jsonb(jsonable_encoder(before or {})),
            Jsonb(jsonable_encoder(after)),
        ),
    )


def secured(request: Request, permission: str, action: Callable, *, role=None, people=False):
    """Recheck authentication and permissions on the same connection as the operation."""
    session, csrf = (
        (request.cookies.get(SESSION_COOKIE), None)
        if request.method in {"GET", "HEAD", "OPTIONS"}
        else native_credentials(request)
    )
    pool = native_pool(request)
    for attempt in range(3):
        try:
            with pool.connection() as conn:
                conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
                if people:
                    lock_people(conn)
                actor = require_actor(conn, session, csrf_token=csrf)
                actor.require(permission, role=role)
                return action(conn, actor)
        except (errors.SerializationFailure, errors.DeadlockDetected) as exc:
            if attempt == 2:
                raise HTTPException(409, "Concurrent change, try again") from exc
        except (errors.UniqueViolation, errors.ExclusionViolation) as exc:
            raise HTTPException(409, "Conflicting record or effective dates") from exc
        except (errors.CheckViolation, errors.ForeignKeyViolation) as exc:
            raise HTTPException(422, "Invalid record or relationship") from exc


def project_scope(conn, actor: NativeActor, project_id: UUID, *, manage=False) -> dict:
    project = required(
        row(conn, "SELECT * FROM people.projects WHERE id=%s", (project_id,)), "Project"
    )
    if actor.organisation_id is None or project["organisation_id"] != actor.organisation_id:
        raise HTTPException(404, "Project not found")
    if "ADMIN" in actor.roles:
        return project
    grant = row(
        conn,
        """SELECT role FROM people.memberships
        WHERE project_id=%s AND user_id=%s AND valid_from<=transaction_timestamp()
        AND (valid_to IS NULL OR valid_to>transaction_timestamp())""",
        (project_id, actor.user_id),
    )
    if not grant or (manage and ("MANAGER" not in actor.roles or grant["role"] != "manager")):
        raise HTTPException(404, "Project not found")
    return project


@router.get("/org-units")
def list_units(
    request: Request, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return secured(
        request,
        "org.manage",
        lambda conn, actor: rows(
            conn,
            "SELECT * FROM people.org_units WHERE organisation_id=%s ORDER BY kind,code LIMIT %s OFFSET %s",
            (actor.organisation_id, limit, offset),
        ),
    )


@router.post("/org-units", status_code=201)
def create_unit(payload: UnitCreate, request: Request):
    def create(conn, actor):
        if payload.kind == "team":
            parent = row(
                conn,
                "SELECT kind FROM people.org_units WHERE id=%s AND organisation_id=%s",
                (payload.parent_id, actor.organisation_id),
            )
            if not parent or parent["kind"] != "department":
                raise HTTPException(422, "A team requires a department parent")
        elif payload.parent_id is not None:
            raise HTTPException(422, "Only teams accept a parent")
        result = row(
            conn,
            """INSERT INTO people.org_units (organisation_id,kind,code,name,parent_id,status)
            VALUES (%s,%s,%s,%s,%s,'active') RETURNING *""",
            (actor.organisation_id, payload.kind, payload.code, payload.name, payload.parent_id),
        )
        audit(conn, actor, "org_unit", "created", result)
        return result

    return secured(request, "org.manage", create, role="ADMIN", people=True)


@router.post("/memberships/department", status_code=201)
def assign_department(payload: DepartmentAssignment, request: Request):
    def assign(conn, actor):
        required(
            row(
                conn,
                "SELECT id FROM people.org_units WHERE id=%s AND kind='department' AND organisation_id=%s",
                (payload.department_id, actor.organisation_id),
            ),
            "Department",
        )
        result = row(
            conn,
            """INSERT INTO people.memberships
            (organisation_id,user_id,unit_id,unit_kind,role,valid_from,actor_id)
            VALUES (%s,%s,%s,'department','member',coalesce(%s,transaction_timestamp()),%s)
            RETURNING *""",
            (
                actor.organisation_id,
                payload.user_id,
                payload.department_id,
                payload.effective_at,
                actor.user_id,
            ),
        )
        audit(conn, actor, "membership", "department_assigned", result)
        return result

    return secured(request, "org.manage", assign, role="ADMIN", people=True)


@router.get("/projects")
def list_projects(
    request: Request, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return secured(
        request,
        "work.read",
        lambda conn, actor: rows(
            conn,
            """
        SELECT p.* FROM people.projects p
        WHERE p.organisation_id=%s AND (%s OR EXISTS (SELECT FROM people.memberships m
           WHERE m.project_id=p.id AND m.user_id=%s
             AND tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()))
        ORDER BY p.code LIMIT %s OFFSET %s
    """,
            (actor.organisation_id, "ADMIN" in actor.roles, actor.user_id, limit, offset),
        ),
    )


@router.post("/projects", status_code=201)
def create_project(payload: ProjectCreate, request: Request):
    def create(conn, actor):
        try:
            ZoneInfo(payload.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, "Invalid project timezone") from exc
        manager = row(
            conn,
            """SELECT id FROM people.users WHERE id=%s AND lower(status)='active' AND organisation_id=%s
            AND people.has_role(id,'MANAGER',transaction_timestamp())""",
            (payload.manager_id, actor.organisation_id),
        )
        if not manager:
            raise HTTPException(422, "Project manager must be an active Manager")
        project = row(
            conn,
            """INSERT INTO people.projects (organisation_id,department_id,code,name,status,timezone)
            VALUES (%s,%s,%s,%s,'active',%s) RETURNING *""",
            (
                actor.organisation_id,
                payload.department_id,
                payload.code,
                payload.name,
                payload.timezone,
            ),
        )
        membership = row(
            conn,
            """INSERT INTO people.memberships
            (organisation_id,user_id,project_id,role,valid_from,actor_id)
            VALUES (%s,%s,%s,'manager',transaction_timestamp(),%s) RETURNING *""",
            (actor.organisation_id, payload.manager_id, project["id"], actor.user_id),
        )
        audit(conn, actor, "project", "created", project)
        audit(conn, actor, "membership", "project_manager_assigned", membership)
        return project

    return secured(request, "project.manage", create, role="ADMIN", people=True)


@router.post("/projects/{project_id}/memberships", status_code=201)
def assign_project_member(project_id: UUID, payload: ProjectMember, request: Request):
    def assign(conn, actor):
        project_scope(conn, actor, project_id, manage=True)
        required(
            row(
                conn,
                "SELECT id FROM people.users WHERE id=%s AND lower(status)='active' AND organisation_id=%s",
                (payload.user_id, actor.organisation_id),
            ),
            "Active user",
        )
        membership = row(
            conn,
            """INSERT INTO people.memberships
            (organisation_id,user_id,project_id,role,valid_from,actor_id)
            VALUES (%s,%s,%s,'member',coalesce(%s,transaction_timestamp()),%s) RETURNING *""",
            (
                actor.organisation_id,
                payload.user_id,
                project_id,
                payload.effective_at,
                actor.user_id,
            ),
        )
        audit(conn, actor, "membership", "project_member_assigned", membership)
        return membership

    return secured(request, "project.manage", assign, people=True)


@router.get("/projects/{project_id}/sprints")
def list_sprints(
    project_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        project_scope(conn, actor, project_id)
        return rows(
            conn,
            """SELECT * FROM work.sprints WHERE project_id=%s
            ORDER BY start_date DESC,id LIMIT %s OFFSET %s""",
            (project_id, limit, offset),
        )

    return secured(request, "work.read", load)


@router.post("/projects/{project_id}/sprints", status_code=201)
def create_sprint(project_id: UUID, payload: SprintCreate, request: Request):
    def create(conn, actor):
        project_scope(conn, actor, project_id, manage=True)
        sprint = row(
            conn,
            """INSERT INTO work.sprints (project_id,name,start_date,end_date,state)
            VALUES (%s,%s,%s,%s,'planned') RETURNING *""",
            (project_id, payload.name, payload.start_date, payload.end_date),
        )
        audit(conn, actor, "sprint", "created", sprint)
        return sprint

    return secured(request, "project.manage", create)


@router.patch("/sprints/{sprint_id}")
def transition_sprint(sprint_id: UUID, payload: SprintTransition, request: Request):
    def transition(conn, actor):
        sprint = required(
            row(conn, "SELECT * FROM work.sprints WHERE id=%s FOR UPDATE", (sprint_id,)), "Sprint"
        )
        project_scope(conn, actor, sprint["project_id"], manage=True)
        previous = {"active": "planned", "closed": "active"}[payload.state]
        if sprint["state"] != previous or sprint["version"] != payload.version:
            raise HTTPException(409, "Sprint state or version changed")
        updated = row(
            conn,
            """UPDATE work.sprints SET state=%s,
            started_at=CASE WHEN %s='active' THEN now() ELSE started_at END,
            closed_at=CASE WHEN %s='closed' THEN now() ELSE closed_at END,
            updated_at=now(),version=version+1 WHERE id=%s RETURNING *""",
            (payload.state, payload.state, payload.state, sprint_id),
        )
        if payload.state == "closed":
            capture_sprint_snapshot(conn, updated)
        audit(conn, actor, "sprint", payload.state, updated, sprint)
        return updated

    return secured(request, "project.manage", transition)


def capture_sprint_snapshot(conn, sprint):
    facts = row(
        conn,
        """SELECT (transaction_timestamp() AT TIME ZONE p.timezone)::date AS business_date,
                  count(wi.id) FILTER (WHERE wi.status='done') AS completed_count,
                  coalesce(sum(si.remaining_minutes) FILTER
                    (WHERE wi.status NOT IN ('done','cancelled')),0)::integer AS remaining_minutes,
                  coalesce((SELECT sum(minutes) FROM work.work_entries WHERE sprint_id=s.id
                    AND kind='worklog' AND state='approved'),0)::integer AS logged_minutes,
                  count(si.id)::integer AS item_count
           FROM work.sprints s JOIN people.projects p ON p.id=s.project_id
           LEFT JOIN work.sprint_items si ON si.sprint_id=s.id AND si.removed_at IS NULL
           LEFT JOIN work.work_items wi ON wi.id=si.item_id
           WHERE s.id=%s GROUP BY s.id,p.timezone""",
        (sprint["id"],),
    )
    if not facts:
        return
    business_date = facts["business_date"]
    completed = facts["completed_count"]
    remaining = facts["remaining_minutes"]
    logged = facts["logged_minutes"]
    item_count = facts["item_count"]
    lock_snapshot(conn, sprint["id"], business_date)
    capacity = capacity_after_approved_leave(
        conn,
        {
            "id": sprint["id"],
            "start_date": sprint["start_date"],
            "end_date": sprint["end_date"],
        },
    )
    prior = row(
        conn,
        """SELECT revision FROM work.sprint_snapshots
           WHERE sprint_id=%s AND business_date=%s AND scope='project' AND user_id IS NULL
           ORDER BY revision DESC LIMIT 1""",
        (sprint["id"], business_date),
    )
    conn.execute(
        """INSERT INTO work.sprint_snapshots
           (sprint_id,business_date,scope,revision,completed_count,remaining_minutes,
            logged_minutes,capacity_minutes,metrics)
           VALUES (%s,%s,'project',%s,%s,%s,%s,%s,%s)""",
        (
            sprint["id"],
            business_date,
            (prior["revision"] + 1) if prior else 1,
            int(completed or 0),
            int(remaining or 0),
            int(logged or 0),
            capacity,
            Jsonb({"item_count": int(item_count or 0)}),
        ),
    )


@router.get("/projects/{project_id}/work-items")
def list_items(
    project_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        project_scope(conn, actor, project_id)
        return rows(
            conn,
            """SELECT * FROM work.work_items WHERE project_id=%s
            ORDER BY created_at DESC,id LIMIT %s OFFSET %s""",
            (project_id, limit, offset),
        )

    return secured(request, "work.read", load)


@router.get("/projects/{project_id}/my-work-items")
def list_my_items(
    project_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        project_scope(conn, actor, project_id)
        return rows(
            conn,
            """SELECT i.* FROM work.work_items i
            WHERE i.project_id=%s AND EXISTS (
                SELECT 1 FROM work.work_assignments a
                WHERE a.item_id=i.id AND a.user_id=%s
                  AND tstzrange(a.valid_from,a.valid_to,'[)') @> transaction_timestamp()
            )
            ORDER BY i.created_at DESC,i.id LIMIT %s OFFSET %s""",
            (project_id, actor.user_id, limit, offset),
        )

    return secured(request, "work.read", load)


@router.post("/projects/{project_id}/work-items", status_code=201)
def create_item(project_id: UUID, payload: ItemCreate, request: Request):
    def create(conn, actor):
        project_scope(conn, actor, project_id)
        item = row(
            conn,
            """INSERT INTO work.work_items
            (project_id,kind,title,description,status,creator_id,due_date)
            VALUES (%s,%s,%s,%s,'open',%s,%s) RETURNING *""",
            (
                project_id,
                payload.kind,
                payload.title,
                payload.description,
                actor.user_id,
                payload.due_date,
            ),
        )
        audit(conn, actor, "work_item", "created", item)
        return item

    return secured(request, "work.write", create)


def scoped_item(conn, actor, item_id, *, lock=False) -> dict:
    sql = "SELECT * FROM work.work_items WHERE id=%s"
    item = required(row(conn, sql + (" FOR UPDATE" if lock else ""), (item_id,)), "Work item")
    project_scope(conn, actor, item["project_id"])
    return item


@router.patch("/work-items/{item_id}")
def update_item(item_id: UUID, payload: ItemUpdate, request: Request):
    def update(conn, actor):
        item = scoped_item(conn, actor, item_id, lock=True)
        if item["creator_id"] != actor.user_id:
            assignee = row(
                conn,
                """SELECT id FROM work.work_assignments
                WHERE item_id=%s AND user_id=%s
                  AND tstzrange(valid_from,valid_to,'[)') @> transaction_timestamp()""",
                (item_id, actor.user_id),
            )
            if not assignee:
                project_scope(conn, actor, item["project_id"], manage=True)
        if item["version"] != payload.version:
            raise HTTPException(409, "Work item version changed")
        result = row(
            conn,
            """UPDATE work.work_items SET title=%s,status=%s,description=%s,due_date=%s,
            closed_at=CASE WHEN %s IN ('done','cancelled') THEN coalesce(closed_at,now()) END,
            version=version+1,updated_at=now() WHERE id=%s RETURNING *""",
            (
                payload.title,
                payload.status,
                payload.description,
                payload.due_date,
                payload.status,
                item_id,
            ),
        )
        audit(conn, actor, "work_item", "updated", result, item)
        return result

    return secured(request, "work.write", update)


@router.post("/work-items/{item_id}/comments", status_code=201)
def add_comment(item_id: UUID, payload: ItemComment, request: Request):
    def add(conn, actor):
        scoped_item(conn, actor, item_id)
        comment = row(
            conn,
            """INSERT INTO work.work_comments (item_id,author_id,body,posted_at,source)
            VALUES (%s,%s,%s,now(),'manual') RETURNING *""",
            (item_id, actor.user_id, payload.body),
        )
        audit(conn, actor, "work_comment", "created", comment)
        return comment

    return secured(request, "work.write", add)


@router.post("/sprints/{sprint_id}/items", status_code=201)
def add_sprint_item(sprint_id: UUID, payload: SprintItemCreate, request: Request):
    def add(conn, actor):
        sprint = required(
            row(conn, "SELECT * FROM work.sprints WHERE id=%s FOR UPDATE", (sprint_id,)), "Sprint"
        )
        project_scope(conn, actor, sprint["project_id"], manage=True)
        if sprint["state"] == "closed":
            raise HTTPException(409, "Sprint is closed")
        result = row(
            conn,
            """INSERT INTO work.sprint_items
            (project_id,sprint_id,item_id,added_at,initial_minutes,remaining_minutes)
            VALUES (%s,%s,%s,now(),%s,%s) RETURNING *""",
            (
                sprint["project_id"],
                sprint_id,
                payload.item_id,
                payload.initial_minutes,
                payload.initial_minutes,
            ),
        )
        audit(conn, actor, "sprint_item", "added", result)
        return result

    return secured(request, "project.manage", add)


@router.post("/work-entries", status_code=201)
def create_work_entry(payload: WorkEntryCreate, request: Request):
    def create(conn, actor):
        if payload.project_id:
            project_scope(conn, actor, payload.project_id, manage=payload.kind == "allocation")
            if "ADMIN" not in actor.roles:
                historical = row(
                    conn,
                    """SELECT m.id FROM people.memberships m
                    JOIN people.projects p ON p.id=m.project_id
                    WHERE p.id=%s AND m.user_id=%s
                      AND (m.valid_from AT TIME ZONE p.timezone)::date <= %s
                      AND (m.valid_to IS NULL OR (m.valid_to AT TIME ZONE p.timezone)::date >= %s)""",
                    (
                        payload.project_id,
                        actor.user_id,
                        payload.business_date,
                        payload.business_date,
                    ),
                )
                if not historical:
                    raise HTTPException(422, "No project membership for that business date")
        if payload.sprint_id:
            sprint = required(
                row(
                    conn,
                    "SELECT * FROM work.sprints WHERE id=%s AND project_id=%s",
                    (payload.sprint_id, payload.project_id),
                ),
                "Sprint",
            )
            if (
                sprint["state"] == "closed"
                or not sprint["start_date"] <= payload.business_date <= sprint["end_date"]
            ):
                raise HTTPException(422, "Entry date falls outside a writable sprint")
        entry = row(
            conn,
            """INSERT INTO work.work_entries
            (kind,user_id,project_id,sprint_id,item_id,business_date,minutes,state,notes)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'submitted',%s) RETURNING *""",
            (
                payload.kind,
                actor.user_id,
                payload.project_id,
                payload.sprint_id,
                payload.item_id,
                payload.business_date,
                payload.minutes,
                payload.notes,
            ),
        )
        audit(conn, actor, "work_entry", "submitted", entry)
        return entry

    return secured(request, "work.write", create)


@router.patch("/work-entries/{entry_id}/decision")
def decide_work_entry(entry_id: UUID, payload: WorkEntryDecision, request: Request):
    def decide(conn, actor):
        entry = required(
            row(conn, "SELECT * FROM work.work_entries WHERE id=%s FOR UPDATE", (entry_id,)),
            "Work entry",
        )
        if entry["project_id"]:
            project_scope(conn, actor, entry["project_id"], manage=True)
        else:
            actor.require("work.approve", role="ADMIN")
        if entry["user_id"] == actor.user_id:
            raise HTTPException(403, "An approver cannot approve their own entry")
        if entry["version"] != payload.version or entry["state"] != "submitted":
            raise HTTPException(409, "Work entry state or version changed")
        result = row(
            conn,
            """UPDATE work.work_entries SET state=%s,approved_by=%s,
            updated_at=now(),version=version+1 WHERE id=%s RETURNING *""",
            (payload.state, actor.user_id, entry_id),
        )
        if payload.state == "approved":
            record_work_evidence(conn, result)
        audit(conn, actor, "work_entry", payload.state, result, entry)
        return result

    return secured(request, "work.approve", decide)


@router.patch("/work-entries/{entry_id}/cancel")
def cancel_leave(entry_id: UUID, payload: WorkEntryCancel, request: Request):
    """Let an employee cancel their own pending or approved leave entry."""

    def cancel(conn, actor):
        entry = required(
            row(conn, "SELECT * FROM work.work_entries WHERE id=%s FOR UPDATE", (entry_id,)),
            "Work entry",
        )
        if entry["user_id"] != actor.user_id or entry["kind"] != "leave":
            raise HTTPException(404, "Leave entry not found")
        if entry["version"] != payload.version:
            raise HTTPException(409, "Work entry version changed")
        if entry["state"] not in {"submitted", "approved"}:
            raise HTTPException(409, "Only pending or approved leave can be cancelled")
        result = row(
            conn,
            """UPDATE work.work_entries SET state='cancelled',updated_at=now(),version=version+1
               WHERE id=%s RETURNING *""",
            (entry_id,),
        )
        audit(conn, actor, "work_entry", "cancelled", result, entry)
        return result

    return secured(request, "work.write", cancel)


@router.get("/work-items/{item_id}")
def get_work_item(item_id: UUID, request: Request):
    def load(conn, actor):
        item = scoped_item(conn, actor, item_id)
        return {
            **item,
            "assignments": rows(
                conn,
                """SELECT * FROM work.work_assignments WHERE item_id=%s
                ORDER BY valid_from DESC,id LIMIT 100""",
                (item_id,),
            ),
            "links": rows(
                conn,
                "SELECT * FROM work.work_links WHERE item_id=%s ORDER BY id LIMIT 100",
                (item_id,),
            ),
            "comments": rows(
                conn,
                """SELECT * FROM work.work_comments WHERE item_id=%s
                ORDER BY posted_at DESC,id LIMIT 100""",
                (item_id,),
            ),
        }

    return secured(request, "work.read", load)


@router.post("/work-items/{item_id}/assignments", status_code=201)
def assign_item(item_id: UUID, payload: ItemAssignment, request: Request):
    def assign(conn, actor):
        item = scoped_item(conn, actor, item_id, lock=True)
        project_scope(conn, actor, item["project_id"], manage=True)
        target = row(
            conn,
            """SELECT m.id FROM people.memberships m JOIN people.users u ON u.id=m.user_id
             WHERE m.project_id=%s AND m.user_id=%s AND u.status='active'
               AND tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()""",
            (item["project_id"], payload.user_id),
        )
        if not target:
            raise HTTPException(422, "Assignee must have an active project membership")
        result = row(
            conn,
            """INSERT INTO work.work_assignments (item_id,user_id,assigned_by,valid_from)
            VALUES (%s,%s,%s,now()) RETURNING *""",
            (item_id, payload.user_id, actor.user_id),
        )
        audit(conn, actor, "work_assignment", "created", result)
        return result

    return secured(request, "work.write", assign)


@router.post("/work-items/{item_id}/links", status_code=201)
def link_item(item_id: UUID, payload: ItemLink, request: Request):
    def link(conn, actor):
        item = scoped_item(conn, actor, item_id)
        project_scope(conn, actor, item["project_id"], manage=True)
        if not row(
            conn,
            "SELECT id FROM work.work_items WHERE id=%s AND project_id=%s",
            (payload.related_id, item["project_id"]),
        ):
            raise HTTPException(404, "Related work item not found")
        if payload.kind == "depends_on" and row(
            conn,
            """WITH RECURSIVE linked(id) AS (
            SELECT %s::uuid
            UNION SELECT l.related_id FROM linked JOIN work.work_links l ON l.item_id=linked.id
              WHERE l.kind='depends_on')
            SELECT id FROM linked WHERE id=%s""",
            (payload.related_id, item_id),
        ):
            raise HTTPException(409, "Dependency would create a cycle")
        result = row(
            conn,
            """INSERT INTO work.work_links (item_id,related_id,kind)
            VALUES (%s,%s,%s) RETURNING *""",
            (item_id, payload.related_id, payload.kind),
        )
        audit(conn, actor, "work_link", "created", result)
        return result

    return secured(request, "work.write", link)


@router.get("/work-entries")
def list_work_entries(
    request: Request,
    project_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        if project_id:
            project_scope(conn, actor, project_id)
        return rows(
            conn,
            """SELECT e.* FROM work.work_entries e
            WHERE EXISTS (SELECT 1 FROM people.users tenant_user
                            WHERE tenant_user.id=e.user_id AND tenant_user.organisation_id=%s)
               AND (%s::uuid IS NULL OR e.project_id=%s)
               AND (e.user_id=%s OR %s OR EXISTS (SELECT 1 FROM people.memberships m
                 WHERE m.user_id=%s AND m.project_id=e.project_id AND m.role='manager'
                   AND tstzrange(m.valid_from,m.valid_to,'[)') @> now()))
            ORDER BY e.business_date DESC,e.id LIMIT %s OFFSET %s""",
            (
                actor.organisation_id,
                project_id,
                project_id,
                actor.user_id,
                "ADMIN" in actor.roles,
                actor.user_id,
                limit,
                offset,
            ),
        )

    return secured(request, "work.read", load)


@router.get("/sprints/{sprint_id}/snapshots")
def list_sprint_snapshots(
    sprint_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        sprint = required(
            row(conn, "SELECT project_id FROM work.sprints WHERE id=%s", (sprint_id,)), "Sprint"
        )
        project_scope(conn, actor, sprint["project_id"])
        return rows(
            conn,
            """SELECT * FROM work.sprint_snapshots WHERE sprint_id=%s
            ORDER BY business_date DESC,revision DESC,id LIMIT %s OFFSET %s""",
            (sprint_id, limit, offset),
        )

    return secured(request, "work.read", load)


@router.post("/sprints/{sprint_id}/retrospective", status_code=201)
def create_retro(sprint_id: UUID, payload: RetroCreate, request: Request):
    def create(conn, actor):
        sprint = required(
            row(conn, "SELECT * FROM work.sprints WHERE id=%s FOR UPDATE", (sprint_id,)), "Sprint"
        )
        project_scope(conn, actor, sprint["project_id"], manage=True)
        if sprint["state"] != "closed":
            raise HTTPException(409, "Close the sprint before publishing a retrospective")
        entries = [
            {"id": str(uuid4()), "kind": "observation", "text": value}
            for value in payload.observations
        ]
        actions = [(str(uuid4()), entry.title) for entry in payload.actions]
        entries.extend(
            {"id": entry_id, "kind": "action", "title": title} for entry_id, title in actions
        )
        retro = row(
            conn,
            """INSERT INTO work.retrospectives (sprint_id,state,entries,published_at)
            VALUES (%s,'published',%s,now()) RETURNING *""",
            (sprint_id, Jsonb(entries)),
        )
        items = []
        for entry_id, title in actions:
            item = row(
                conn,
                """INSERT INTO work.work_items
                (project_id,kind,title,status,creator_id,retro_id,retro_entry_key)
                VALUES (%s,'action',%s,'open',%s,%s,%s) RETURNING *""",
                (sprint["project_id"], title, actor.user_id, retro["id"], entry_id),
            )
            audit(conn, actor, "work_item", "created_from_retro", item)
            items.append(item)
        audit(conn, actor, "retrospective", "published", retro)
        return {**retro, "work_items": items}

    return secured(request, "project.manage", create)


@router.get("/sprints/{sprint_id}/retrospective")
def get_retro(sprint_id: UUID, request: Request):
    def load(conn, actor):
        sprint = required(
            row(conn, "SELECT project_id FROM work.sprints WHERE id=%s", (sprint_id,)), "Sprint"
        )
        project_scope(conn, actor, sprint["project_id"])
        return required(
            row(conn, "SELECT * FROM work.retrospectives WHERE sprint_id=%s", (sprint_id,)),
            "Retrospective",
        )

    return secured(request, "work.read", load)


def record_work_evidence(conn, entry) -> None:
    conn.execute(
        """INSERT INTO intelligence.evidence
        (evidence_key,revision,employee_id,project_id,sprint_id,department_id,manager_id,
         source_kind,source_id,source_revision,occurred_at,visibility,content)
        SELECT %s,1,%s,%s,%s,p.department_id,(SELECT m.user_id FROM people.memberships m
            WHERE m.project_id=p.id AND m.role='manager' AND
              tstzrange(m.valid_from,m.valid_to,'[)') @> (%s::timestamp AT TIME ZONE p.timezone)
            LIMIT 1),
            'work_entry',%s,%s,now(),'employee',%s
        FROM (VALUES (1)) AS seed(n) LEFT JOIN people.projects p ON p.id=%s""",
        (
            uuid4(),
            entry["user_id"],
            entry["project_id"],
            entry["sprint_id"],
            entry["business_date"],
            entry["id"],
            entry["version"],
            Jsonb(
                jsonable_encoder(
                    {
                        "kind": entry["kind"],
                        "business_date": entry["business_date"],
                        "minutes": entry["minutes"],
                    }
                )
            ),
            entry["project_id"],
        ),
    )


@router.get("/evidence")
def list_evidence(
    request: Request,
    project_id: UUID | None = None,
    employee_id: UUID | None = None,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        if project_id:
            project_scope(conn, actor, project_id)
        return rows(
            conn,
            """SELECT e.id,e.source_kind,e.source_id,e.source_revision,e.employee_id,
            e.project_id,e.occurred_at,e.content FROM intelligence.evidence e
            WHERE EXISTS (SELECT 1 FROM people.users tenant_user
                            WHERE tenant_user.id=e.employee_id AND tenant_user.organisation_id=%s)
              AND (%s::uuid IS NULL OR e.project_id=%s) AND (%s::uuid IS NULL OR e.employee_id=%s)
              AND (e.employee_id=%s OR %s OR (e.manager_id=%s AND EXISTS (SELECT 1
                    FROM people.memberships m WHERE m.user_id=%s AND m.project_id=e.project_id
                      AND m.role='manager' AND tstzrange(m.valid_from,m.valid_to,'[)') @> now())))
            ORDER BY e.occurred_at DESC,e.id LIMIT %s OFFSET %s""",
            (
                actor.organisation_id,
                project_id,
                project_id,
                employee_id,
                employee_id,
                actor.user_id,
                "ADMIN" in actor.roles,
                actor.user_id,
                actor.user_id,
                limit,
                offset,
            ),
        )

    return secured(request, "ai.read", load)


@router.post("/memberships/department-transfer", status_code=201)
def transfer_department(payload: DepartmentAssignment, request: Request):
    def transfer(conn, actor):
        effective = row(
            conn, "SELECT coalesce(%s,transaction_timestamp()) AS at", (payload.effective_at,)
        )["at"]
        if row(conn, "SELECT %s < transaction_timestamp() AS past", (effective,))["past"]:
            raise HTTPException(
                422, "Department transfers require a present or future effective date"
            )
        required(
            row(
                conn,
                "SELECT id FROM people.org_units WHERE id=%s AND kind='department' AND organisation_id=%s",
                (payload.department_id, actor.organisation_id),
            ),
            "Department",
        )
        previous = required(
            row(
                conn,
                """SELECT * FROM people.memberships
                WHERE organisation_id=%s AND user_id=%s AND unit_kind='department' AND role='member'
                  AND valid_from<%s AND tstzrange(valid_from,valid_to,'[)') @> %s
                FOR UPDATE""",
                (actor.organisation_id, payload.user_id, effective, effective),
            ),
            "Existing department membership",
        )
        if previous["unit_id"] == payload.department_id:
            raise HTTPException(409, "User already belongs to that department")
        closed = row(
            conn,
            """UPDATE people.memberships SET valid_to=%s,end_reason='department_transfer',
            updated_at=now(),version=version+1 WHERE id=%s RETURNING *""",
            (effective, previous["id"]),
        )
        replacement = row(
            conn,
            """INSERT INTO people.memberships
            (organisation_id,user_id,unit_id,unit_kind,role,valid_from,valid_to,actor_id)
            VALUES (%s,%s,%s,'department','member',%s,%s,%s) RETURNING *""",
            (
                actor.organisation_id,
                payload.user_id,
                payload.department_id,
                effective,
                previous["valid_to"],
                actor.user_id,
            ),
        )
        audit(conn, actor, "membership", "department_membership_ended", closed, previous)
        audit(conn, actor, "membership", "department_transferred", replacement)
        return replacement

    return secured(request, "org.manage", transfer, role="ADMIN", people=True)


@router.get("/projects/{project_id}/memberships")
def list_project_members(
    project_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        project_scope(conn, actor, project_id)
        return rows(
            conn,
            """
            SELECT m.id,m.user_id,u.display_name,m.role,m.valid_from,m.valid_to
            FROM people.memberships m JOIN people.users u ON u.id=m.user_id
            WHERE m.project_id=%s AND u.status='active'
              AND tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()
            ORDER BY u.display_name,m.id LIMIT %s OFFSET %s
        """,
            (project_id, limit, offset),
        )

    return secured(request, "work.read", load)
