"""Work entry resubmission and structured retrospective contributions."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints

from .relational_sprint_operations import get_sprint
from .relational_work import (
    Name,
    Version,
    audit,
    create_assignment,
    project_scope,
    required,
    router,
    row,
    rows,
    secured,
    validate_entry_scope,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class Resubmit(BaseModel):
    version: Version
    business_date: date
    minutes: int = Field(ge=0, le=1440)
    notes: Text


class RetroEntry(BaseModel):
    kind: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
    text: Text
    item_id: UUID | None = None


class EditRetroEntry(BaseModel):
    version: Version
    text: Text


class ConvertAction(BaseModel):
    title: Name
    due_date: date | None = None
    owner_id: UUID | None = None


# Columns of the team's retro sheet; managers and admins can add, rename or remove them.
DEFAULT_RETRO_FIELDS = {
    "positive": "What went well?",
    "blocker": "Challenges/blockers",
    "unclosed": "Review unclosed tickets",
    "bug": "Bugs identified (platform bugs)",
    "previous_bug": "Review bugs from previous sprint tickets",
    "improvement": "What could we improve?",
}


class RetroFields(BaseModel):
    version: Version
    fields: dict[str, Name] = Field(min_length=1, max_length=16)


def retro_fields(retro):
    """Configured fields in their saved order; jsonb does not keep object key order."""
    config = next((v for v in retro["entries"] if v["kind"] == "field_configuration"), None)
    if not config:
        return DEFAULT_RETRO_FIELDS
    order = [k for k in config.get("order", []) if k in config["fields"]]
    return {k: config["fields"][k] for k in order + sorted(set(config["fields"]) - set(order))}


@router.put("/sprints/{sprint_id}/retrospective/fields")
def configure_retro_fields(sprint_id: UUID, payload: RetroFields, request: Request):
    def save(conn, actor):
        import re

        _, retro = load_retro(conn, actor, sprint_id, manage=True)
        if payload.version != retro["version"]:
            raise HTTPException(409, "Retrospective version changed")
        if any(
            not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key)
            or key in {"field_configuration", "action", "observation"}
            for key in payload.fields
        ):
            raise HTTPException(422, "Use unique field keys with letters, numbers, or underscores")
        entries = [v for v in retro["entries"] if v["kind"] != "field_configuration"]
        entries.append(
            {
                "id": str(uuid4()),
                "kind": "field_configuration",
                "fields": payload.fields,
                "order": list(payload.fields),
            }
        )
        return save_entries(conn, actor, retro, entries, "fields_configured")

    return secured(request, "project.manage", save)


@router.get("/sprints/{sprint_id}/retrospective/suggestions")
def suggest_retro_entries(sprint_id: UUID, request: Request):
    """Suggestions per retro field from the sprint tickets the reader may see."""

    def suggest(conn, actor):
        from datetime import UTC, datetime

        from .relational_sprint_operations import manages_project, scope_at, visible_tickets
        from .retro_suggestions import suggest as provide
        from .sprint_progress import describe

        sprint, retro = load_retro(conn, actor, sprint_id)
        manager = manages_project(conn, actor, sprint["project_id"])
        names = {
            str(v["user_id"]): v["display_name"]
            for v in rows(
                conn,
                """SELECT DISTINCT m.user_id,u.display_name FROM people.memberships m
                JOIN people.users u ON u.id=m.user_id WHERE m.project_id=%s""",
                (sprint["project_id"],),
            )
        }
        now = datetime.now(UTC)

        def described(target):
            items = [v for v in scope_at(conn, target) if v.get("included", True)]
            return [
                describe(v, names, now, target["end_date"], target["state"] == "closed")
                for v in visible_tickets(items, actor, manager)
            ]

        previous = row(
            conn,
            """SELECT * FROM work.sprints WHERE project_id=%s AND state='closed' AND end_date<%s
            ORDER BY end_date DESC,id LIMIT 1""",
            (sprint["project_id"], sprint["start_date"]),
        )
        fields = retro_fields(retro)
        return provide(
            {
                "fields": fields,
                "tickets": described(sprint),
                "previous_tickets": described(previous) if previous else [],
                "existing": [v.get("text", "") for v in retro["entries"] if v.get("text")],
            }
        )

    return secured(request, "work.read", suggest)


class LeaveEdit(BaseModel):
    version: Version
    business_date: date
    minutes: int = Field(ge=1, le=1440)
    leave_kind: Literal["planned", "unplanned"]


@router.patch("/work-entries/{entry_id}/leave")
def edit_leave(entry_id: UUID, payload: LeaveEdit, request: Request):
    def change(conn, actor):
        entry = required(
            row(
                conn,
                "SELECT * FROM work.work_entries WHERE id=%s AND kind='leave' FOR UPDATE",
                (entry_id,),
            ),
            "Leave",
        )
        if entry["user_id"] != actor.user_id and "ADMIN" not in actor.roles:
            if not entry["project_id"]:
                raise HTTPException(404, "Leave not found")
            project_scope(conn, actor, entry["project_id"], manage=True)
        if entry["version"] != payload.version:
            raise HTTPException(409, "Leave version changed")
        validate_entry_scope(
            conn,
            actor,
            entry["project_id"],
            entry["sprint_id"],
            None,
            payload.business_date,
            entry["user_id"],
        )
        result = row(
            conn,
            """
            UPDATE work.work_entries SET minutes=%s,business_date=%s,state='submitted',approved_by=NULL,
                details=%s,version=version+1,updated_at=now() WHERE id=%s RETURNING *
        """,
            (
                payload.minutes,
                payload.business_date,
                Jsonb(entry["details"] | {"leave_kind": payload.leave_kind}),
                entry_id,
            ),
        )
        audit(conn, actor, "work_entry", "leave_updated", result, entry)
        return result

    return secured(request, "work.write", change)


@router.get("/work-entries/{entry_id}/history")
def entry_history(
    entry_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        entry = required(
            row(conn, "SELECT * FROM work.work_entries WHERE id=%s", (entry_id,)), "Work entry"
        )
        if entry["user_id"] != actor.user_id and "ADMIN" not in actor.roles:
            if not entry["project_id"]:
                raise HTTPException(404, "Work entry not found")
            actor.require("work.approve")
            project_scope(conn, actor, entry["project_id"], manage=True)
        return rows(
            conn,
            """
            SELECT h.*,u.display_name AS actor_name FROM work.v_work_entry_history h
            LEFT JOIN people.users u ON u.id=h.actor_id WHERE entity_id=%s
            ORDER BY occurred_at DESC,id DESC LIMIT %s OFFSET %s
        """,
            (entry_id, limit, offset),
        )

    return secured(request, "work.read", load)


@router.post("/work-entries/{entry_id}/resubmit")
def resubmit_entry(entry_id: UUID, payload: Resubmit, request: Request):
    def update(conn, actor):
        entry = required(
            row(
                conn,
                "SELECT * FROM work.work_entries WHERE id=%s AND user_id=%s FOR UPDATE",
                (entry_id, actor.user_id),
            ),
            "Work entry",
        )
        if (
            entry["kind"] != "worklog"
            or entry["state"] != "rejected"
            or entry["version"] != payload.version
        ):
            raise HTTPException(409, "Only the latest rejected worklog can be corrected")
        validate_entry_scope(
            conn,
            actor,
            entry["project_id"],
            entry["sprint_id"],
            entry["item_id"],
            payload.business_date,
            actor.user_id,
        )
        updated = row(
            conn,
            """
            UPDATE work.work_entries SET business_date=%s,minutes=%s,notes=%s,state='submitted',
                approved_by=NULL,details=details-'decision_reason',updated_at=now(),version=version+1
            WHERE id=%s RETURNING *
        """,
            (payload.business_date, payload.minutes, payload.notes, entry_id),
        )
        audit(conn, actor, "work_entry", "resubmitted", updated, entry)
        return updated

    return secured(request, "work.write", update)


def action_rows(conn, condition, params, *, limit=100, offset=0):
    return rows(
        conn,
        f"""
        SELECT i.id,i.title,i.status,i.archived_at,i.due_date,i.closed_at,i.retro_id,i.retro_entry_key,last_done.occurred_at AS last_completed_at,
            r.sprint_id,
            ARRAY(SELECT u.display_name FROM work.work_assignments a JOIN people.users u ON u.id=a.user_id
                WHERE a.item_id=i.id AND tstzrange(a.valid_from,a.valid_to,'[)') @> coalesce(i.closed_at,now())
                ORDER BY u.display_name) AS owners
        FROM work.work_items i JOIN work.retrospectives r ON r.id=i.retro_id
        LEFT JOIN LATERAL (
            SELECT h.occurred_at FROM work.v_work_item_history h
            WHERE h.entity_id=i.id AND h.entity_kind='work_item'
              AND h.after_data->>'status'='done' AND h.before_data->>'status' IS DISTINCT FROM 'done'
            ORDER BY h.occurred_at DESC,h.id DESC LIMIT 1
        ) last_done ON true
        WHERE i.kind='action' AND {condition}
        ORDER BY i.created_at DESC,i.id LIMIT %s OFFSET %s
    """,
        (*params, limit, offset),
    )


@router.get("/projects/{project_id}/retrospective-actions")
def history_actions(
    project_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        project_scope(conn, actor, project_id)
        return action_rows(conn, "i.project_id=%s", (project_id,), limit=limit, offset=offset)

    return secured(request, "work.read", load)


def load_retro(conn, actor, sprint_id, *, manage=False):
    sprint, _ = get_sprint(conn, actor, sprint_id, manage)
    retro = required(
        row(conn, "SELECT * FROM work.retrospectives WHERE sprint_id=%s FOR UPDATE", (sprint_id,)),
        "Retrospective",
    )
    return sprint, retro


def save_entries(conn, actor, retro, entries, event):
    updated = row(
        conn,
        """
        UPDATE work.retrospectives SET entries=%s,updated_at=now(),version=version+1
        WHERE id=%s RETURNING *
    """,
        (Jsonb(entries), retro["id"]),
    )
    audit(conn, actor, "retrospective", event, updated, retro)
    return updated


@router.post("/sprints/{sprint_id}/retrospective/entries", status_code=201)
def append_entry(sprint_id: UUID, payload: RetroEntry, request: Request):
    def add(conn, actor):
        sprint, retro = load_retro(conn, actor, sprint_id)
        if payload.kind not in retro_fields(retro):
            raise HTTPException(422, "Choose a configured retrospective field")
        if payload.item_id and not row(
            conn,
            "SELECT id FROM work.work_items WHERE id=%s AND project_id=%s",
            (payload.item_id, sprint["project_id"]),
        ):
            raise HTTPException(422, "Linked work item must belong to the sprint project")
        context = payload.model_dump(mode="json", exclude_none=True)
        entry = context | {
            "id": str(uuid4()),
            "author_id": str(actor.user_id),
            "created_at": row(conn, "SELECT now() AS at")["at"].isoformat(),
        }
        return save_entries(conn, actor, retro, retro["entries"] + [entry], "entry_added")

    return secured(request, "work.write", add)


@router.patch("/sprints/{sprint_id}/retrospective/entries/{entry_id}")
def edit_entry(sprint_id: UUID, entry_id: UUID, payload: EditRetroEntry, request: Request):
    def edit(conn, actor):
        _, retro = load_retro(conn, actor, sprint_id)
        entry = required(
            next((e for e in retro["entries"] if e["id"] == str(entry_id)), None),
            "Retrospective entry",
        )
        if entry.get("author_id") != str(actor.user_id):
            raise HTTPException(403, "Only the author can edit this entry")
        if entry["kind"] == "action" or retro["version"] != payload.version:
            raise HTTPException(409, "Retrospective entry or version changed")
        updated = entry | {
            "text": payload.text,
            "edited_at": row(conn, "SELECT now() AS at")["at"].isoformat(),
        }
        return save_entries(
            conn,
            actor,
            retro,
            [updated if e["id"] == str(entry_id) else e for e in retro["entries"]],
            "entry_updated",
        )

    return secured(request, "work.write", edit)


@router.post("/sprints/{sprint_id}/retrospective/entries/{entry_id}/action", status_code=201)
def convert(sprint_id: UUID, entry_id: UUID, payload: ConvertAction, request: Request):
    def create(conn, actor):
        sprint, retro = load_retro(conn, actor, sprint_id, manage=True)
        source = required(
            next((e for e in retro["entries"] if e["id"] == str(entry_id)), None),
            "Retrospective entry",
        )
        if source["kind"] in {"action", "comment"}:
            raise HTTPException(422, "Choose an observation to convert")
        if row(
            conn,
            "SELECT id FROM work.work_items WHERE retro_id=%s AND retro_entry_key=%s",
            (retro["id"], str(entry_id)),
        ):
            raise HTTPException(409, "This observation already has a tracked action")
        action = row(
            conn,
            """
            INSERT INTO work.work_items (project_id,kind,title,description,status,creator_id,retro_id,
                retro_entry_key,due_date) VALUES (%s,'action',%s,%s,'open',%s,%s,%s,%s) RETURNING *
        """,
            (
                sprint["project_id"],
                payload.title,
                source["text"],
                actor.user_id,
                retro["id"],
                str(entry_id),
                payload.due_date,
            ),
        )
        audit(conn, actor, "work_item", "created_from_retro", action)
        if payload.owner_id:
            create_assignment(conn, actor, action, payload.owner_id)
        if source.get("item_id"):
            link = row(
                conn,
                """
                INSERT INTO work.work_links (item_id,related_id,kind) VALUES (%s,%s,'relates_to') RETURNING *
            """,
                (action["id"], UUID(source["item_id"])),
            )
            audit(conn, actor, "work_link", "created", link)
        return action

    return secured(request, "project.manage", create)


@router.get("/work-items/{item_id}/effort")
def ticket_effort(item_id: UUID, request: Request):
    def load(conn, actor):
        from .relational_work import scoped_item

        item = scoped_item(conn, actor, item_id)
        project = item["project_id"]
        manager = "ADMIN" in actor.roles or (
            "MANAGER" in actor.roles
            and row(
                conn,
                """
            SELECT 1 FROM people.memberships WHERE project_id=%s AND user_id=%s AND role='manager'
              AND tstzrange(valid_from,valid_to,'[)') @> now()
        """,
                (project, actor.user_id),
            )
        )
        members = rows(
            conn,
            """
            SELECT e.user_id,u.display_name,sum(e.minutes) AS minutes FROM work.work_entries e
            JOIN people.users u ON u.id=e.user_id
            WHERE e.item_id=%s AND e.project_id=%s AND e.kind='worklog' AND e.state='approved'
            GROUP BY e.user_id,u.display_name ORDER BY u.display_name,e.user_id
        """,
            (item_id, project),
        )
        return {
            "approved_minutes": sum(v["minutes"] for v in members),
            "members": [v for v in members if manager or v["user_id"] == actor.user_id],
        }

    return secured(request, "report.read", load)
