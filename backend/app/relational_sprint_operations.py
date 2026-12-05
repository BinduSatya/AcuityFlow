"""Sprint scope, audited corrections, and worksheet metrics."""

from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .relational_capacity import capacity, days, schedule, validate_dates
from .relational_work import (
    Minutes,
    SprintCreate,
    Version,
    audit,
    capture_sprint_snapshot,
    project_scope,
    require_current_item,
    required,
    router,
    row,
    rows,
    scoped_item,
    secured,
    sprint_rules,
)


class SprintConfiguration(SprintCreate):
    version: Version


class ScopeEdit(BaseModel):
    version: Version
    estimate_minutes: Minutes | None = None
    destination_id: UUID | None = None


class Correction(BaseModel):
    snapshot_id: UUID
    reason: str = Field(min_length=1, max_length=2000)
    completed_count: int = Field(ge=0, le=2147483647)
    remaining_minutes: int = Field(ge=0, le=2147483647)
    logged_minutes: int = Field(ge=0, le=2147483647)
    capacity_minutes: int = Field(ge=0, le=2147483647)


def get_sprint(conn, actor, sprint_id, manage=False):
    query = "SELECT * FROM work.sprints WHERE id=%s" + (" FOR UPDATE" if manage else "")
    sprint = required(row(conn, query, (sprint_id,)), "Sprint")
    return sprint, project_scope(conn, actor, sprint["project_id"], manage=manage)


def latest_snapshot(conn, sprint_id):
    return row(
        conn,
        """
        SELECT * FROM work.sprint_snapshots WHERE sprint_id=%s AND scope='project' AND user_id IS NULL
        ORDER BY business_date DESC,revision DESC,id DESC LIMIT 1
    """,
        (sprint_id,),
    )


def live_scope(conn, sprint_id):
    return rows(
        conn,
        """
        SELECT si.*,si.id AS sprint_item_id,si.removed_at IS NULL AS included,
            coalesce(si.estimate_minutes,si.initial_minutes) AS current_estimate_minutes,
            i.title,i.kind,i.status,i.category_id,i.priority,i.severity,i.retro_id,i.due_date,i.updated_at AS ticket_updated_at,
            ARRAY(SELECT a.user_id FROM work.work_assignments a WHERE a.item_id=i.id
                AND tstzrange(a.valid_from,a.valid_to,'[)') @> now() ORDER BY a.user_id) AS assignee_ids,
            i.status='blocked' OR EXISTS (
                SELECT FROM work.work_links l JOIN work.work_items b ON b.id=l.related_id
                WHERE l.item_id=i.id AND l.kind='depends_on' AND b.status NOT IN ('done','cancelled')
            ) AS blocked
        FROM work.sprint_items si JOIN work.work_items i ON i.id=si.item_id
        WHERE si.sprint_id=%s ORDER BY si.added_at,si.id
    """,
        (sprint_id,),
    )


def scope_at(conn, sprint, snapshot=None):
    if sprint["state"] != "closed":
        return live_scope(conn, sprint["id"])
    if snapshot is None:
        snapshot = latest_snapshot(conn, sprint["id"])
    if snapshot and "items" in snapshot["metrics"]:
        return snapshot["metrics"]["items"]
    return rows(
        conn,
        """
        SELECT d.*,si.id,si.version,si.entry_kind,si.predecessor_id,
            coalesce(si.estimate_minutes,si.initial_minutes) AS current_estimate_minutes
        FROM work.v_sprint_ticket_details d JOIN work.sprint_items si ON si.id=d.sprint_item_id
        WHERE d.sprint_id=%s ORDER BY d.added_at,d.sprint_item_id
    """,
        (sprint["id"],),
    )


def effort_rows(conn, sprint):
    return rows(
        conn,
        """
        SELECT e.item_id,e.user_id,i.category_id,sum(e.minutes) AS minutes
        FROM work.work_entries e LEFT JOIN work.work_items i ON i.id=e.item_id
        WHERE e.state='approved' AND e.kind='worklog' AND e.project_id=%s
          AND e.business_date BETWEEN %s AND %s AND (e.sprint_id=%s OR (e.sprint_id IS NULL
            AND NOT EXISTS (SELECT FROM work.sprints other WHERE other.project_id=e.project_id
                AND other.id<>%s AND e.business_date BETWEEN other.start_date AND other.end_date)))
        GROUP BY e.item_id,e.user_id,i.category_id
    """,
        (
            sprint["project_id"],
            sprint["start_date"],
            sprint["end_date"],
            sprint["id"],
            sprint["id"],
        ),
    )


def metrics(conn, sprint, project):
    scope = live_scope(conn, sprint["id"])
    included = [item for item in scope if item["included"]]
    baseline = sprint["planning_baseline"]
    baseline_ids = {item["id"] for item in (baseline or {}).get("items", [])}
    removed = [
        item
        for item in scope
        if item["removed_at"]
        and (not sprint["started_at"] or item["removed_at"] >= sprint["started_at"])
    ]
    added = (
        [item for item in included + removed if str(item["id"]) not in baseline_ids]
        if baseline
        else []
    )
    calendar = (baseline or {}).get("schedule") or schedule(
        conn, project, sprint["start_date"], sprint["end_date"]
    )
    members = capacity(conn, project, sprint, calendar)
    rules = sprint["capacity_rules"]
    effort = effort_rows(conn, sprint)
    by_ticket = {}
    categories = {}
    names = {
        c["id"]: c["name"]
        for c in rows(
            conn,
            """
        SELECT id,coalesce(config->>'name',setting_key) AS name FROM ops.settings WHERE kind='category'
    """,
        )
    }

    def category(key):
        return categories.setdefault(
            key,
            {
                "category_id": key,
                "category": names.get(key, "Uncategorized"),
                "item_count": 0,
                "completed_count": 0,
                "initial_minutes": 0,
                "estimate_minutes": 0,
                "actual_minutes": 0,
                "remaining_minutes": 0,
            },
        )

    for entry in effort:
        category(entry["category_id"])["actual_minutes"] += entry["minutes"]
        if entry["item_id"]:
            by_ticket.setdefault(entry["item_id"], {})[str(entry["user_id"])] = entry["minutes"]
    for item in scope:
        item["actual_by_user"] = by_ticket.get(item["item_id"], {})
        item["actual_minutes"] = sum(item["actual_by_user"].values())
        item["category"] = names.get(item["category_id"], "Uncategorized")
    from .sprint_github_effort import attach_github_facts

    attach_github_facts(conn, project["id"], scope)
    for item in scope:
        if "github_effort" in item:
            local_minutes = sum(by_ticket.get(item["item_id"], {}).values())
            category(item["category_id"])["actual_minutes"] += (
                item["actual_minutes"] - local_minutes
            )
        if item["included"]:
            values = category(item["category_id"])
            values["item_count"] += 1
            values["completed_count"] += item["status"] == "done"
            values["initial_minutes"] += item["initial_minutes"]
            values["estimate_minutes"] += item["current_estimate_minutes"]
            if item["status"] not in {"done", "cancelled"}:
                values["remaining_minutes"] += item["remaining_minutes"]
    from .sprint_sheet import build_sheet

    sheet = build_sheet(conn, sprint, project, calendar, members, scope)
    return {
        "item_count": len(included),
        "items": scope,
        "baseline": baseline,
        "schedule": calendar,
        "completed_count": sum(i["status"] == "done" for i in included),
        "unresolved_count": sum(i["status"] not in {"done", "cancelled"} for i in included),
        "cancelled_count": sum(i["status"] == "cancelled" for i in included),
        "remaining_minutes": sum(v["remaining_minutes"] for v in categories.values()),
        "logged_minutes": sum(v["actual_minutes"] for v in categories.values()),
        "capacity_minutes": sheet["available_minutes"],
        "capacity_rules": rules,
        "sheet": sheet,
        "estimate_minutes": sum(i["current_estimate_minutes"] for i in included),
        "blocked_count": sum(
            i["blocked"] and i["status"] not in {"done", "cancelled"} for i in included
        ),
        "removed_count": len(removed),
        "removed_minutes": sum(i["current_estimate_minutes"] for i in removed),
        "added_count": len(added) if baseline else None,
        "added_minutes": sum(i["initial_minutes"] for i in added) if baseline else None,
        "carried_in": sum(i["entry_kind"] == "carried" for i in included),
        "capacity": members,
        "categories": sorted(categories.values(), key=lambda v: v["category"]),
    }


def review_contributions(conn, sprint, timezone):
    return rows(
        conn,
        """
        SELECT coalesce(f.reviewer_id,p.reviewer_id) AS reviewer_id,
            coalesce(f.feedback_assignments,0) AS feedback_assignments,
            coalesce(f.submitted_feedback,0) AS submitted_feedback,coalesce(p.pr_reviews,0) AS pr_reviews
        FROM (SELECT * FROM work.v_sprint_reviewer_metrics WHERE sprint_id=%s) f
        FULL JOIN (
            SELECT reviewer_id,count(*) AS pr_reviews FROM work.v_verified_pr_reviews
            WHERE project_id=%s AND (occurred_at AT TIME ZONE %s)::date BETWEEN %s AND %s
            GROUP BY reviewer_id
        ) p USING (reviewer_id)
        ORDER BY reviewer_id
    """,
        (sprint["id"], sprint["project_id"], timezone, sprint["start_date"], sprint["end_date"]),
    )


def public_snapshot(snapshot):
    return snapshot | {
        "metrics": {
            k: v
            for k, v in snapshot["metrics"].items()
            if k not in {"capacity", "reviewers", "items"}
        }
    }


@router.put("/sprints/{sprint_id}/configuration")
def configure(sprint_id: UUID, payload: SprintConfiguration, request: Request):
    def save(conn, actor):
        sprint, project = get_sprint(conn, actor, sprint_id, True)
        if sprint["state"] != "planned" or sprint["version"] != payload.version:
            raise HTTPException(409, "Sprint state or version changed")
        validate_dates(conn, project, payload.start_date, payload.end_date)
        updated = row(
            conn,
            """
            UPDATE work.sprints SET name=%s,start_date=%s,end_date=%s,capacity_rules=%s,
                updated_at=now(),version=version+1 WHERE id=%s RETURNING *
        """,
            (
                payload.name,
                payload.start_date,
                payload.end_date,
                Jsonb(
                    {
                        k: v
                        for k, v in sprint["capacity_rules"].items()
                        if k not in {"working_days", "holidays", "activity_days"}
                    }
                    | sprint_rules(payload)
                ),
                sprint_id,
            ),
        )
        audit(conn, actor, "sprint", "configured", updated, sprint)
        return updated

    return secured(request, "project.manage", save)


@router.get("/sprints/{sprint_id}/items")
def list_scope(
    sprint_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        sprint, project = get_sprint(conn, actor, sprint_id)
        from .sprint_github_effort import attach_github_facts

        values = scope_at(conn, sprint)
        if sprint["state"] != "closed":
            attach_github_facts(conn, project["id"], values)
        values = visible_tickets(values, actor, manages_project(conn, actor, project["id"]))
        return [
            {k: v for k, v in item.items() if k not in {"actual_by_user", "actual_minutes"}}
            for item in values[offset : offset + limit]
        ]

    return secured(request, "work.read", load)


@router.post("/sprints/{sprint_id}/items/{scope_id}/{operation}")
def edit_scope(
    sprint_id: UUID,
    scope_id: UUID,
    operation: Literal["estimate", "remove", "move", "carry"],
    payload: ScopeEdit,
    request: Request,
):
    def edit(conn, actor):
        transfer = operation in {"move", "carry"}
        if transfer and (not payload.destination_id or payload.destination_id == sprint_id):
            raise HTTPException(422, "Select a different destination sprint")
        identifiers = sorted([sprint_id, payload.destination_id]) if transfer else [sprint_id]
        locked = {
            identifier: get_sprint(conn, actor, identifier, True)[0] for identifier in identifiers
        }
        sprint = locked[sprint_id]
        if (sprint["state"] == "closed") != (operation == "carry"):
            raise HTTPException(409, "Sprint state does not allow this change")
        item = required(
            row(
                conn,
                "SELECT * FROM work.sprint_items WHERE id=%s AND sprint_id=%s FOR UPDATE",
                (scope_id, sprint_id),
            ),
            "Sprint item",
        )
        if item["version"] != payload.version or item["removed_at"]:
            raise HTTPException(409, "Sprint item scope or version changed")
        if operation == "estimate":
            if payload.estimate_minutes is None:
                raise HTTPException(422, "Estimate is required")
            changed = row(
                conn,
                """
                UPDATE work.sprint_items SET estimate_minutes=%s,updated_at=now(),version=version+1
                WHERE id=%s RETURNING *
            """,
                (payload.estimate_minutes, scope_id),
            )
            audit(conn, actor, "sprint_item", "estimate_updated", changed, item)
        elif operation != "carry":
            changed = row(
                conn,
                """
                UPDATE work.sprint_items SET removed_at=now(),updated_at=now(),version=version+1
                WHERE id=%s RETURNING *
            """,
                (scope_id,),
            )
            audit(conn, actor, "sprint_item", "moved_out" if transfer else "removed", changed, item)
        if sprint["state"] == "active":
            capture_sprint_snapshot(conn, sprint)
        if not transfer:
            return changed
        destination = locked[payload.destination_id]
        if destination["project_id"] != sprint["project_id"] or destination["state"] == "closed":
            raise HTTPException(422, "Destination must be a writable sprint in the same project")
        ticket = scoped_item(conn, actor, item["item_id"])
        require_current_item(ticket)
        remaining = item["remaining_minutes"]
        if operation == "carry":
            frozen = next(
                (v for v in scope_at(conn, sprint) if str(v["id"]) == str(scope_id)), None
            )
            if destination["start_date"] <= sprint["end_date"]:
                raise HTTPException(422, "Carry-forward requires a later sprint")
            if (
                not frozen
                or frozen["status"] not in {"open", "in_progress", "blocked"}
                or ticket["status"] in {"done", "cancelled"}
            ):
                raise HTTPException(409, "Only unfinished work can carry forward")
            if frozen["remaining_minutes"] is not None:
                remaining = frozen["remaining_minutes"]
        kind = "carried" if operation == "carry" else "moved"
        updated = row(
            conn,
            """
            INSERT INTO work.sprint_items (project_id,sprint_id,item_id,added_at,initial_minutes,
                remaining_minutes,predecessor_id,entry_kind)
            VALUES (%s,%s,%s,now(),%s,%s,%s,%s) RETURNING *
        """,
            (
                sprint["project_id"],
                destination["id"],
                ticket["id"],
                remaining if payload.estimate_minutes is None else payload.estimate_minutes,
                remaining,
                scope_id,
                kind,
            ),
        )
        audit(conn, actor, "sprint_item", kind, updated)
        if destination["state"] == "active":
            capture_sprint_snapshot(conn, destination)
        return updated

    return secured(request, "project.manage", edit)


@router.post("/sprints/{sprint_id}/snapshot-corrections", status_code=201)
def correct(sprint_id: UUID, payload: Correction, request: Request):
    def revise(conn, actor):
        sprint, _ = get_sprint(conn, actor, sprint_id, True)
        current = latest_snapshot(conn, sprint_id)
        if sprint["state"] != "closed" or not current or current["id"] != payload.snapshot_id:
            raise HTTPException(409, "Select the latest snapshot of a closed sprint")
        reason = payload.reason.strip()
        if not reason or payload.completed_count > current["metrics"].get("item_count", 2147483647):
            raise HTTPException(422, "Enter a reason and a completed count within final scope")
        details = current["metrics"] | {
            "corrects_snapshot_id": str(current["id"]),
            "correction_reason": reason,
            "corrected_by": str(actor.user_id),
        }
        updated = row(
            conn,
            """
            INSERT INTO work.sprint_snapshots (sprint_id,business_date,scope,revision,completed_count,
                remaining_minutes,logged_minutes,capacity_minutes,metrics)
            VALUES (%s,%s,'project',%s,%s,%s,%s,%s,%s) RETURNING *
        """,
            (
                sprint_id,
                current["business_date"],
                current["revision"] + 1,
                payload.completed_count,
                payload.remaining_minutes,
                payload.logged_minutes,
                payload.capacity_minutes,
                Jsonb(details),
            ),
        )
        result = public_snapshot(updated)
        audit(
            conn,
            actor,
            "sprint_snapshot",
            "corrected",
            result | {"version": result["revision"]},
            public_snapshot(current),
            reason=reason,
        )
        return result

    return secured(request, "project.manage", revise)


def burndown_history(conn, sprint):
    return rows(
        conn,
        """
        SELECT b.*,s.metrics FROM work.v_sprint_burndown_series b JOIN work.sprint_snapshots s
            ON s.id=b.snapshot_id WHERE b.sprint_id=%s ORDER BY b.business_date
    """,
        (sprint["id"],),
    )


def burndown(conn, sprint, calendar, timezone, total_minutes, live=None, burned_of=None):
    """Ideal remaining hours against hours actually burned, one row per sprint day.

    The ideal line starts from the worksheet's available hours (bandwidth, dev days and
    leave already applied) and falls evenly across working days. Burned hours come from
    daily snapshots of GitHub title effort, with today's live value when it is available.
    """
    from .sprint_sheet import ideal_series

    history = burndown_history(conn, sprint)
    today = row(conn, "SELECT (now() AT TIME ZONE %s)::date AS day", (timezone,))["day"]
    ideal = ideal_series(calendar, total_minutes) if total_minutes is not None else {}
    burned_of = burned_of or (lambda snapshot: snapshot["logged_minutes"])
    index = 0
    latest = None
    result = []
    for day in days(sprint["start_date"], sprint["end_date"]):
        while index < len(history) and history[index]["business_date"] <= day:
            latest = history[index]
            index += 1
        actual = latest if day <= today else None
        burned = burned_of(actual) if actual else None
        if day == today and live is not None:
            burned = live["burned_minutes"]
        result.append(
            {
                "business_date": day,
                "working_day": calendar[day.isoformat()] > 0,
                "ideal_minutes": ideal.get(day.isoformat()),
                "burned_minutes": burned,
                "actual_remaining_minutes": max(0, total_minutes - burned)
                if burned is not None and total_minutes is not None
                else None,
                "remaining_minutes": live["remaining_minutes"]
                if day == today and live is not None
                else actual["remaining_minutes"]
                if actual
                else None,
                "snapshot_date": actual["business_date"] if actual else None,
                "added_count": actual["metrics"].get("added_count") if actual else None,
                "removed_count": actual["metrics"].get("removed_count") if actual else None,
            }
        )
    return result


def summary(sprint, snapshot, details):
    fields = (
        "item_count",
        "completed_count",
        "remaining_minutes",
        "logged_minutes",
        "capacity_minutes",
        "estimate_minutes",
        "blocked_count",
        "added_count",
        "added_minutes",
        "removed_count",
        "removed_minutes",
        "carried_in",
        "unresolved_count",
        "cancelled_count",
    )
    result = {k: (snapshot or {}).get(k, details.get(k)) for k in fields}
    result["snapshot_revision"] = snapshot["revision"] if snapshot else None
    result["correction_reason"] = details.get("correction_reason")
    result["corrected_by"] = details.get("corrected_by")
    result["baseline_minutes"] = (sprint["planning_baseline"] or {}).get("estimate_minutes")
    result["baseline_count"] = (sprint["planning_baseline"] or {}).get("item_count")
    result["estimate_variance_minutes"] = (
        result["estimate_minutes"] - result["baseline_minutes"]
        if result["estimate_minutes"] is not None and result["baseline_minutes"] is not None
        else None
    )
    result["completion_percent"] = (
        round(result["completed_count"] * 100 / result["item_count"], 1)
        if result["item_count"]
        else None
    )
    return result


def carried_out(conn, sprint_id):
    return row(
        conn,
        """
        SELECT count(DISTINCT child.predecessor_id) AS count FROM work.sprint_items child
        JOIN work.sprint_items source ON source.id=child.predecessor_id
        WHERE source.sprint_id=%s AND child.entry_kind='carried'
    """,
        (sprint_id,),
    )["count"]


def own_burned(actor):
    """Burned minutes of the actor's own tickets in a snapshot, when it recorded tickets."""

    def burned(snapshot):
        items = snapshot["metrics"].get("items")
        if items is None:
            return None
        return sum(v.get("actual_minutes") or 0 for v in visible_tickets(items, actor, False))

    return burned


def manages_project(conn, actor, project_id):
    return "ADMIN" in actor.roles or (
        "MANAGER" in actor.roles
        and bool(
            row(
                conn,
                """
            SELECT 1 FROM people.memberships WHERE project_id=%s AND user_id=%s AND role='manager'
              AND tstzrange(valid_from,valid_to,'[)') @> now()
        """,
                (project_id, actor.user_id),
            )
        )
    )


def visible_tickets(items, actor, manages):
    if manages:
        return items
    owner = str(actor.user_id)
    result = []
    for item in items:
        if not any(
            str(user) == owner
            for user in (item.get("assignee_ids") or []) + item.get("github_owner_ids", [])
        ):
            continue
        own = {k: v for k, v in item.get("actual_by_user", {}).items() if k == owner}
        visible = item | {
            "assignee_ids": [actor.user_id],
            "actual_by_user": own,
            "actual_minutes": sum(own.values()),
            # Never expose co-assignees to an employee, with or without title effort.
            "github_owner_ids": [actor.user_id],
            "github_assignees": [],
        }
        if "github_effort" in item:
            effort = [v for v in item["github_effort"] if str(v["user_id"]) == owner]
            visible.update(
                github_effort=effort,
                github_assignees=[v["login"] for v in effort if v["login"]],
                current_estimate_minutes=sum(v["estimated_minutes"] for v in effort),
                remaining_minutes=sum(
                    max(0, v["estimated_minutes"] - v["burned_minutes"]) for v in effort
                ),
            )
        result.append(visible)
    return result


def worksheet_data(conn, actor, sprint, project):
    sprint_id = sprint["id"]
    snapshot = latest_snapshot(conn, sprint_id) if sprint["state"] == "closed" else None
    details = snapshot["metrics"] if snapshot else metrics(conn, sprint, project)
    members = details.get("capacity")
    if members is None:
        members = rows(
            conn,
            """
            SELECT v.*,u.display_name,v.capacity_minutes AS available_minutes
            FROM work.v_sprint_member_capacity v JOIN people.users u ON u.id=v.user_id
            WHERE v.sprint_id=%s ORDER BY u.display_name,u.id
        """,
            (sprint_id,),
        )
    manager = manages_project(conn, actor, project["id"])
    visible = [v for v in members if manager or str(v["user_id"]) == str(actor.user_id)]
    users = {str(v["user_id"]) for v in visible}
    items = details["items"] if "items" in details else scope_at(conn, sprint, snapshot)
    items = visible_tickets(items, actor, manager)
    tickets = [
        {
            **v,
            "actual_by_user": {
                user: amount
                for user, amount in v.get("actual_by_user", {}).items()
                if user in users
            },
        }
        for v in items
    ]
    calendar = details.get("schedule") or schedule(
        conn, project, sprint["start_date"], sprint["end_date"]
    )
    carry_out = carried_out(conn, sprint_id)
    reviewers = details.get("reviewers")
    if reviewers is None:
        reviewers = review_contributions(conn, sprint, project["timezone"])
    reviewers = [
        r
        for r in reviewers
        if "review.read" in actor.permissions
        and ("ADMIN" in actor.roles or str(r["reviewer_id"]) == str(actor.user_id))
    ]
    categories = details.get("categories")
    if categories is None:
        categories = rows(
            conn,
            """
            SELECT v.*,coalesce(s.config->>'name',s.setting_key,'Uncategorized') AS category
            FROM work.v_sprint_category_metrics v LEFT JOIN ops.settings s
                ON s.id::text=v.category_id AND s.kind='category'
            WHERE v.sprint_id=%s ORDER BY category,v.category_id
        """,
            (sprint_id,),
        )
    from .sprint_sheet import (
        build_sheet,
        category_summary,
        header_editable,
        local_today,
        ticket_rows,
    )

    all_items = details["items"] if "items" in details else scope_at(conn, sprint, snapshot)
    sheet = details.get("sheet") or build_sheet(conn, sprint, project, calendar, members, all_items)
    names = {str(v["user_id"]): v["display_name"] for v in members}
    ended = sprint["state"] == "closed" or local_today(conn, project) > sprint["end_date"]
    sheet_rows = ticket_rows(tickets, names, ended)
    sheet_members = [v for v in sheet["members"] if str(v["user_id"]) in users]
    total = sum(v["available_minutes"] for v in sheet_members)
    report_summary = summary(sprint, snapshot, details) | {"carried_out": carry_out}
    live = None if snapshot else {
        "burned_minutes": sum(v["burned_minutes"] or 0 for v in sheet_rows),
        "remaining_minutes": sum(
            v.get("remaining_minutes") or 0
            for v in tickets
            if v["included"] and v["status"] not in {"done", "cancelled"}
        ),
    }
    daily = burndown(
        conn,
        sprint,
        calendar,
        project["timezone"],
        total,
        live,
        None if manager else own_burned(actor),
    )
    worksheet_sheet = {
        "config": sheet["config"],
        "members": sheet_members,
        "available_minutes": total,
        "estimated_minutes": sum(v["estimated_minutes"] or 0 for v in sheet_rows),
        "burned_minutes": sum(v["burned_minutes"] or 0 for v in sheet_rows),
        "rows": sheet_rows,
        "categories": category_summary(sheet_rows),
        "header_editable": manager and sprint["state"] != "closed"
        and header_editable(conn, sprint, project),
        "can_edit_bandwidth": manager and sprint["state"] != "closed",
        "can_edit_leave": sprint["state"] != "closed",
    }
    if not manager:
        assigned = [v for v in tickets if v["included"]]
        complete = sum(v["status"] == "done" for v in assigned)
        report_summary = {
            "item_count": len(assigned),
            "completed_count": complete,
            "completion_percent": round(100 * complete / len(assigned), 1) if assigned else None,
            "blocked_count": sum(
                v.get("blocked", False) and v["status"] not in {"done", "cancelled"}
                for v in assigned
            ),
            "remaining_minutes": sum(
                v.get("remaining_minutes") or 0
                for v in assigned
                if v["status"] not in {"done", "cancelled"}
            ),
            "estimate_minutes": sum(v["current_estimate_minutes"] for v in assigned),
            "logged_minutes": sum(v.get("actual_minutes") or 0 for v in assigned),
            "capacity_minutes": total,
        }
        categories = []
    return {
        "sheet": worksheet_sheet,
        "summary": report_summary,
        "tickets": tickets,
        "capacity": visible,
        "categories": categories,
        "reviewers": reviewers,
        "days": daily,
        "working_days": sum(value > 0 for value in calendar.values()),
        "capacity_rules": details.get("capacity_rules", sprint["capacity_rules"]),
    }


@router.get("/sprints/{sprint_id}/worksheet")
def worksheet(sprint_id: UUID, request: Request):
    def load(conn, actor):
        sprint, project = get_sprint(conn, actor, sprint_id)
        return worksheet_data(conn, actor, sprint, project)

    return secured(request, "report.read", load)


@router.get("/projects/{project_id}/sprint-comparisons")
def comparisons(
    project_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        project_scope(conn, actor, project_id)
        if not manages_project(conn, actor, project_id):
            return []
        sprints = rows(
            conn,
            """SELECT * FROM work.sprints WHERE project_id=%s AND state='closed'
            ORDER BY end_date DESC,id LIMIT %s OFFSET %s""",
            (project_id, limit, offset),
        )
        result = []
        for sprint in sprints:
            snapshot = latest_snapshot(conn, sprint["id"])
            result.append(
                {
                    "sprint_id": sprint["id"],
                    "name": sprint["name"],
                    "end_date": sprint["end_date"],
                    "carried_out": carried_out(conn, sprint["id"]),
                    **summary(sprint, snapshot, snapshot["metrics"] if snapshot else {}),
                }
            )
        return result

    return secured(request, "report.read", load)

