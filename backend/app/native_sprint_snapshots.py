"""Capture immutable daily snapshots for the native PostgreSQL sprint API."""

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb


def lock_snapshot(conn, sprint_id, business_date: date) -> None:
    """Serialize project/day snapshot writes without granting the worker row updates."""
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        (f"native-sprint-snapshot:{sprint_id}:{business_date.isoformat()}",),
    )


def capacity_after_approved_leave(conn, sprint: dict) -> int:
    """Subtract approved leave from sprint allocations, shared across concurrent projects.

    Leave is stored in minutes. Company leave is distributed across the employee's
    active sprint allocations in proportion to those allocations; project leave is
    distributed across that project's overlapping active sprints. This prevents a
    company leave entry from being deducted once per project.
    """
    sprint_id = sprint["id"]
    start_date = sprint["start_date"]
    end_date = sprint["end_date"]
    candidates = conn.execute(
        """SELECT id, project_id, start_date, end_date
           FROM work.sprints
           WHERE state='active' AND start_date <= %s AND end_date >= %s
           UNION
           SELECT id, project_id, start_date, end_date FROM work.sprints WHERE id=%s""",
        (end_date, start_date, sprint_id),
    ).fetchall()
    candidate_by_id = {
        row[0]: {"id": row[0], "project_id": row[1], "start_date": row[2], "end_date": row[3]}
        for row in candidates
    }
    if sprint_id not in candidate_by_id:
        return 0

    allocations = conn.execute(
        """SELECT sprint_id, user_id, sum(minutes)::bigint
           FROM work.work_entries
           WHERE kind='allocation' AND state='approved'
             AND sprint_id = ANY(%s)
           GROUP BY sprint_id, user_id""",
        (list(candidate_by_id),),
    ).fetchall()
    allocated = {(sid, uid): int(minutes or 0) for sid, uid, minutes in allocations}
    target_capacity = sum(minutes for (sid, _), minutes in allocated.items() if sid == sprint_id)
    users = {uid for _, uid in allocated}
    if not users:
        return 0

    leaves = conn.execute(
        """SELECT user_id, business_date, project_id, sum(minutes)::bigint
           FROM work.work_entries
           WHERE kind='leave' AND state='approved'
             AND business_date BETWEEN %s AND %s AND user_id = ANY(%s)
           GROUP BY user_id, business_date, project_id""",
        (start_date, end_date, list(users)),
    ).fetchall()
    leave_by_day: dict[tuple, list[tuple[object | None, int]]] = {}
    for user_id, leave_date, leave_project, minutes in leaves:
        leave_by_day.setdefault((user_id, leave_date), []).append(
            (leave_project, int(minutes or 0))
        )

    deduction = Decimal(0)
    for (user_id, leave_date), day_leaves in leave_by_day.items():
        eligible_all = [
            item
            for item in candidate_by_id.values()
            if item["start_date"] <= leave_date <= item["end_date"]
        ]
        target_allocation = allocated.get((sprint_id, user_id), 0)
        project_leave_minutes = 0
        for leave_project, minutes in day_leaves:
            if leave_project is None:
                continue
            eligible_project = [
                item for item in eligible_all if item["project_id"] == leave_project
            ]
            denominator = sum(allocated.get((item["id"], user_id), 0) for item in eligible_project)
            applied_leave = min(minutes, denominator)
            project_leave_minutes += applied_leave
            if (
                denominator
                and target_allocation
                and any(item["id"] == sprint_id for item in eligible_project)
            ):
                deduction += Decimal(applied_leave * target_allocation) / Decimal(denominator)

        company_leave = sum(minutes for project, minutes in day_leaves if project is None)
        denominator = sum(allocated.get((item["id"], user_id), 0) for item in eligible_all)
        if (
            denominator
            and target_allocation
            and any(item["id"] == sprint_id for item in eligible_all)
        ):
            # Project-specific leave takes precedence; company leave only uses remaining capacity.
            applied_leave = min(company_leave, max(0, denominator - project_leave_minutes))
            deduction += Decimal(applied_leave * target_allocation) / Decimal(denominator)
    return max(0, target_capacity - int(deduction.to_integral_value()))


def capture_daily_sprint_snapshots(conn, when: datetime) -> int:
    """Record the current project view once per day, and version it if facts change."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError("Snapshot time must be timezone-aware")
    sprints = conn.execute(
        """SELECT s.id, s.project_id, s.start_date, s.end_date, p.timezone
           FROM work.sprints s JOIN people.projects p ON p.id=s.project_id
           WHERE s.state='active' AND p.status='active'
           ORDER BY s.id"""
    ).fetchall()
    captured = 0
    for sprint_id, project_id, start_date, end_date, timezone in sprints:
        business_date = when.astimezone(ZoneInfo(timezone)).date()
        if not start_date <= business_date <= end_date:
            continue
        lock_snapshot(conn, sprint_id, business_date)
        snapshot = conn.execute(
            """SELECT count(wi.id) FILTER (WHERE wi.status='done'),
                      coalesce(sum(si.remaining_minutes) FILTER
                          (WHERE wi.status NOT IN ('done','cancelled')),0)::bigint,
                      (SELECT coalesce(sum(minutes),0)::bigint FROM work.work_entries
                       WHERE sprint_id=%s AND kind='worklog' AND state='approved'
                         AND business_date <= %s),
                      count(si.id)::integer
               FROM work.sprints s
               LEFT JOIN work.sprint_items si ON si.sprint_id=s.id AND si.removed_at IS NULL
               LEFT JOIN work.work_items wi ON wi.id=si.item_id
               WHERE s.id=%s GROUP BY s.id""",
            (sprint_id, business_date, sprint_id),
        ).fetchone()
        completed_count, remaining_minutes, logged_minutes, item_count = snapshot
        capacity_minutes = capacity_after_approved_leave(
            conn,
            {"id": sprint_id, "start_date": start_date, "end_date": end_date},
        )
        values = (
            int(completed_count or 0),
            int(remaining_minutes or 0),
            int(logged_minutes or 0),
            capacity_minutes,
            {"item_count": int(item_count or 0)},
        )
        from .relational_work import rows
        from .sprint_github_effort import attach_github_facts

        tickets = rows(
            conn,
            """
            SELECT i.id AS item_id,i.status,si.remaining_minutes,true AS included,
                ARRAY(SELECT a.user_id FROM work.work_assignments a WHERE a.item_id=i.id
                      AND tstzrange(a.valid_from,a.valid_to,'[)') @> %s) AS assignee_ids
            FROM work.sprint_items si JOIN work.work_items i ON i.id=si.item_id
            WHERE si.sprint_id=%s AND si.removed_at IS NULL
        """,
            (when, sprint_id),
        )
        original = {ticket["item_id"]: ticket["remaining_minutes"] for ticket in tickets}
        attach_github_facts(conn, project_id, tickets)
        github = [ticket for ticket in tickets if "github_effort" in ticket]
        if github:
            from fastapi.encoders import jsonable_encoder

            logged = conn.execute(
                """
                SELECT coalesce(sum(minutes),0) FROM work.work_entries WHERE sprint_id=%s
                AND kind='worklog' AND state='approved' AND business_date<=%s AND item_id=ANY(%s)
            """,
                (sprint_id, business_date, [ticket["item_id"] for ticket in github]),
            ).fetchone()[0]
            remaining_delta = sum(
                ticket["remaining_minutes"] - original[ticket["item_id"]]
                for ticket in github
                if ticket["status"] not in {"done", "cancelled"}
            )
            values = (
                values[0],
                values[1] + remaining_delta,
                values[2] - int(logged) + sum(ticket["actual_minutes"] for ticket in github),
                values[3],
                values[4]
                | {"github_ticket_count": len(github), "items": jsonable_encoder(tickets)},
            )
        prior = conn.execute(
            """SELECT id, revision, completed_count, remaining_minutes, logged_minutes,
                      capacity_minutes, metrics
               FROM work.sprint_snapshots
               WHERE sprint_id=%s AND business_date=%s AND scope='project' AND user_id IS NULL
               ORDER BY revision DESC LIMIT 1""",
            (sprint_id, business_date),
        ).fetchone()
        if prior and tuple(prior[2:]) == values:
            continue
        revision = (prior[1] + 1) if prior else 1
        conn.execute(
            """INSERT INTO work.sprint_snapshots
               (sprint_id,business_date,scope,revision,completed_count,remaining_minutes,
                logged_minutes,capacity_minutes,metrics)
               VALUES (%s,%s,'project',%s,%s,%s,%s,%s,%s)""",
            (sprint_id, business_date, revision, *values[:4], Jsonb(values[4])),
        )
        captured += 1
    return captured
