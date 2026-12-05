"""Read the native dashboard views after checking sprint-level project scope."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request

from .relational_sprint_operations import latest_snapshot, manages_project, worksheet_data
from .relational_work import project_scope, required, row, rows, secured

router = APIRouter(prefix="/api/v2", tags=["Relational sprint reporting"])
DashboardView = Literal["overview", "burndown", "tickets", "capacity", "categories", "reviewers"]
VIEWS = {
    "overview": ("v_sprint_overview", "sprint_id"),
    "burndown": ("v_sprint_burndown_series", "business_date"),
    "tickets": ("v_sprint_ticket_details", "added_at, sprint_item_id"),
    "capacity": ("v_sprint_member_capacity", "user_id"),
    "categories": ("v_sprint_category_metrics", "category_id NULLS FIRST"),
    "reviewers": ("v_sprint_reviewer_metrics", "reviewer_id"),
}


@router.get("/sprints/{sprint_id}/dashboard/{view}")
def sprint_dashboard(
    sprint_id: UUID,
    view: DashboardView,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    def load(conn, actor):
        sprint = required(
            row(conn, "SELECT * FROM work.sprints WHERE id = %s", (sprint_id,)), "Sprint"
        )
        project = project_scope(conn, actor, sprint["project_id"])
        if view == "reviewers":
            actor.require("review.read")
        latest = latest_snapshot(conn, sprint_id) if sprint["state"] == "closed" else None
        has_metrics = latest and "items" in latest["metrics"]
        restricted = not manages_project(conn, actor, project["id"])
        if restricted or ((has_metrics or sprint["state"] != "closed") and view != "burndown"):
            sheet = worksheet_data(conn, actor, sprint, project)
            if view == "overview":
                metadata = row(
                    conn, "SELECT * FROM work.v_sprint_overview WHERE sprint_id=%s", (sprint_id,)
                )
                if restricted:
                    keys = {"sprint_id", "project_id", "name", "state", "start_date", "end_date", "started_at", "closed_at"}
                    metadata = {k:v for k,v in metadata.items() if k in keys}
                values = [metadata | sheet["summary"]]
            else:
                values = sheet["days" if view == "burndown" else view]
            return values[offset : offset + limit]
        table, order = VIEWS[view]
        source = f"work.{table}"
        filters = "sprint_id = %s"
        if view == "tickets":
            source = """(
                SELECT detail.*,
                    CASE WHEN i.updated_at <= detail.as_of THEN i.priority
                         ELSE previous.after_data->>'priority' END AS priority,
                    CASE WHEN i.updated_at <= detail.as_of THEN i.severity
                         ELSE previous.after_data->>'severity' END AS severity
                FROM work.v_sprint_ticket_details detail JOIN work.work_items i ON i.id=detail.item_id
                LEFT JOIN LATERAL (
                    SELECT h.after_data FROM work.v_work_item_history h
                    WHERE h.entity_kind IN ('work_item','work.work_items') AND h.entity_id=i.id
                        AND h.after_data ? 'status'
                        AND h.occurred_at<=detail.as_of AND i.updated_at>detail.as_of
                    ORDER BY h.occurred_at DESC,h.entity_revision DESC,h.id DESC LIMIT 1
                ) previous ON true
            ) report"""
        elif view == "categories":
            source = """(
                SELECT metrics.*,coalesce(s.config->>'name',s.setting_key) AS category
                FROM work.v_sprint_category_metrics metrics LEFT JOIN ops.settings s
                    ON s.id::text=metrics.category_id AND s.kind='category'
            ) report"""
        parameters = (sprint_id,)
        if view == "capacity" and "ADMIN" not in actor.roles:
            filters += """ AND (user_id = %s OR (%s AND EXISTS (
                SELECT FROM people.memberships m WHERE m.project_id = %s AND m.user_id = %s
                  AND m.role = 'manager'
                  AND tstzrange(m.valid_from, m.valid_to, '[)') @> transaction_timestamp()
            )))"""
            parameters += (
                actor.user_id,
                "MANAGER" in actor.roles,
                sprint["project_id"],
                actor.user_id,
            )
        elif view == "reviewers":
            actor.require("review.read")
            if "ADMIN" not in actor.roles:
                filters += " AND reviewer_id = %s"
                parameters += (actor.user_id,)
        return rows(
            conn,
            f"SELECT * FROM {source} WHERE {filters} ORDER BY {order} LIMIT %s OFFSET %s",
            (*parameters, limit, offset),
        )

    return secured(request, "report.read", load)
