"""Build reporting views from sprint history, approvals, and snapshot revisions."""

from alembic import op

revision = "0009_native_dashboards"
down_revision = "0008_native_github"

VIEWS = {
    "v_sprint_burndown_series": """
        SELECT DISTINCT ON (s.id, snap.business_date)
            s.id AS sprint_id, s.project_id, snap.business_date, snap.id AS snapshot_id,
            snap.revision, snap.created_at, snap.completed_count, snap.remaining_minutes,
            snap.logged_minutes, snap.capacity_minutes
        FROM work.sprints s
        JOIN work.sprint_snapshots snap ON snap.sprint_id = s.id
        WHERE snap.scope = 'project' AND snap.user_id IS NULL
        ORDER BY s.id, snap.business_date, snap.revision DESC, snap.id DESC
    """,
    "v_sprint_ticket_details": """
        SELECT s.id AS sprint_id, s.project_id, si.id AS sprint_item_id, wi.id AS item_id,
            wi.kind, si.added_at, si.removed_at, point.as_of,
            (si.removed_at IS NULL
                OR si.removed_at > coalesce(s.closed_at, transaction_timestamp())) AS included,
            CASE WHEN wi.updated_at <= point.as_of THEN wi.title
                 ELSE previous.after_data->>'title' END AS title,
            CASE WHEN wi.updated_at <= point.as_of THEN wi.status
                 ELSE previous.after_data->>'status' END AS status,
            CASE WHEN wi.updated_at <= point.as_of THEN wi.category_id::text
                 ELSE previous.after_data->>'category_id' END AS category_id,
            si.initial_minutes,
            CASE WHEN si.updated_at <= point.as_of THEN si.remaining_minutes END AS remaining_minutes,
            ARRAY(
                SELECT a.user_id FROM work.work_assignments a
                WHERE a.item_id = wi.id AND a.valid_from <= point.as_of
                    AND (a.valid_to IS NULL OR a.valid_to > point.as_of)
                ORDER BY a.user_id
            ) AS assignee_ids
        FROM work.sprints s
        JOIN work.sprint_items si ON si.sprint_id = s.id AND si.project_id = s.project_id
        JOIN work.work_items wi ON wi.id = si.item_id AND wi.project_id = s.project_id
        CROSS JOIN LATERAL (
            SELECT least(coalesce(s.closed_at, transaction_timestamp()),
                         coalesce(si.removed_at, transaction_timestamp())) AS as_of
        ) point
        LEFT JOIN LATERAL (
            SELECT h.after_data FROM ops.history h
            WHERE h.entity_kind IN ('work_item', 'work.work_items') AND h.entity_id = wi.id
                AND h.occurred_at <= point.as_of AND wi.updated_at > point.as_of
            ORDER BY h.occurred_at DESC, h.entity_revision DESC, h.id DESC LIMIT 1
        ) previous ON true
        WHERE si.added_at <= coalesce(s.closed_at, transaction_timestamp())
    """,
    "v_sprint_member_capacity": """
        WITH roster AS (
            SELECT DISTINCT s.id AS sprint_id, s.project_id, m.user_id
            FROM work.sprints s JOIN people.projects p ON p.id = s.project_id
            JOIN people.memberships m ON m.project_id = s.project_id
                AND m.valid_from < least(
                    (s.end_date + 1)::timestamp AT TIME ZONE p.timezone,
                    coalesce(s.closed_at, 'infinity'::timestamptz)
                )
                AND (m.valid_to IS NULL
                     OR m.valid_to > s.start_date::timestamp AT TIME ZONE p.timezone)
        ), measured AS (
            SELECT s.id AS sprint_id, s.project_id, e.user_id,
                sum(e.minutes) FILTER (WHERE e.kind = 'allocation') AS allocated_minutes,
                sum(e.minutes) FILTER (WHERE e.kind = 'worklog') AS logged_minutes,
                sum(e.minutes) FILTER (WHERE e.kind = 'leave') AS approved_leave_minutes
            FROM work.sprints s JOIN work.work_entries e ON e.sprint_id = s.id
                AND e.project_id = s.project_id AND e.state = 'approved'
                AND e.business_date BETWEEN s.start_date AND s.end_date
                AND (s.closed_at IS NULL OR e.updated_at <= s.closed_at)
                AND e.kind IN ('allocation', 'worklog', 'leave')
            GROUP BY s.id, s.project_id, e.user_id
        ), latest AS (
            SELECT DISTINCT ON (s.id, snap.user_id)
                s.id AS sprint_id, s.project_id, snap.user_id, snap.business_date,
                snap.revision, snap.capacity_minutes
            FROM work.sprints s JOIN work.sprint_snapshots snap ON snap.sprint_id = s.id
            WHERE snap.scope = 'member' AND snap.user_id IS NOT NULL
            ORDER BY s.id, snap.user_id, snap.business_date DESC, snap.revision DESC, snap.id DESC
        ), members AS (
            SELECT sprint_id, project_id, user_id FROM roster
            UNION SELECT sprint_id, project_id, user_id FROM measured
            UNION SELECT sprint_id, project_id, user_id FROM latest
        )
        SELECT members.sprint_id, members.project_id, members.user_id,
            measured.allocated_minutes, measured.logged_minutes, measured.approved_leave_minutes,
            latest.capacity_minutes, latest.business_date AS capacity_business_date,
            latest.revision AS capacity_revision
        FROM members
        LEFT JOIN measured USING (sprint_id, project_id, user_id)
        LEFT JOIN latest USING (sprint_id, project_id, user_id)
    """,
    "v_sprint_category_metrics": """
        SELECT sprint_id, project_id, category_id,
            count(*) AS item_count,
            CASE WHEN bool_and(status IS NOT NULL)
                THEN count(*) FILTER (WHERE status = 'done') END AS completed_count,
            sum(initial_minutes) AS initial_minutes,
            CASE WHEN bool_and(status IS NOT NULL
                               AND (status IN ('done', 'cancelled') OR remaining_minutes IS NOT NULL))
                THEN sum(CASE WHEN status IN ('done', 'cancelled') THEN 0 ELSE remaining_minutes END)
                END AS remaining_minutes
        FROM work.v_sprint_ticket_details
        WHERE included
        GROUP BY sprint_id, project_id, category_id
    """,
    "v_sprint_reviewer_metrics": """
        SELECT s.id AS sprint_id, s.project_id,
            coalesce(f.author_id, f.assignee_id) AS reviewer_id,
            count(*) AS feedback_assignments,
            count(*) FILTER (WHERE f.submitted_at IS NOT NULL) AS submitted_feedback
        FROM work.sprints s
        JOIN review.review_submissions f ON f.project_id = s.project_id AND f.kind = 'feedback'
        WHERE coalesce(f.author_id, f.assignee_id) IS NOT NULL
            AND f.period_start <= s.end_date AND f.period_end >= s.start_date
        GROUP BY s.id, s.project_id, coalesce(f.author_id, f.assignee_id)
    """,
    "v_sprint_overview": """
        SELECT s.id AS sprint_id, s.project_id, s.name, s.state, s.start_date, s.end_date,
            s.started_at, s.closed_at, captured.snapshot_id, captured.business_date AS snapshot_date,
            captured.revision AS snapshot_revision,
            CASE WHEN s.state = 'closed' THEN
                    CASE WHEN jsonb_typeof(snapshot.metrics->'item_count') = 'number'
                         THEN (snapshot.metrics->>'item_count')::numeric END
                 ELSE live.item_count END AS item_count,
            CASE WHEN s.state = 'closed' THEN captured.completed_count
                 ELSE live.completed_count END AS completed_count,
            CASE WHEN s.state = 'closed' THEN captured.remaining_minutes
                 ELSE live.remaining_minutes END AS remaining_minutes,
            CASE WHEN s.state = 'closed' THEN captured.logged_minutes
                 ELSE current_entries.logged_minutes END AS logged_minutes,
            CASE WHEN s.state = 'closed' THEN captured.capacity_minutes END AS capacity_minutes,
            CASE WHEN s.state <> 'closed' THEN current_entries.allocated_minutes
                 END AS allocated_minutes
        FROM work.sprints s
        LEFT JOIN LATERAL (
            SELECT b.* FROM work.v_sprint_burndown_series b WHERE b.sprint_id = s.id
            ORDER BY b.business_date DESC LIMIT 1
        ) captured ON true
        LEFT JOIN work.sprint_snapshots snapshot ON snapshot.id = captured.snapshot_id
        LEFT JOIN LATERAL (
            SELECT count(*) AS item_count,
                CASE WHEN count(*) = 0 OR bool_and(d.status IS NOT NULL)
                     THEN count(*) FILTER (WHERE d.status = 'done') END AS completed_count,
                CASE WHEN count(*) = 0 THEN 0
                     WHEN bool_and(d.status IS NOT NULL
                                   AND (d.status IN ('done', 'cancelled')
                                        OR d.remaining_minutes IS NOT NULL))
                     THEN sum(CASE WHEN d.status IN ('done', 'cancelled') THEN 0
                                   ELSE d.remaining_minutes END) END AS remaining_minutes
            FROM work.v_sprint_ticket_details d WHERE d.sprint_id = s.id AND d.included
        ) live ON s.state <> 'closed'
        LEFT JOIN LATERAL (
            SELECT sum(e.minutes) FILTER (WHERE e.kind = 'worklog') AS logged_minutes,
                sum(e.minutes) FILTER (WHERE e.kind = 'allocation') AS allocated_minutes
            FROM work.work_entries e WHERE e.sprint_id = s.id AND e.project_id = s.project_id
              AND e.state = 'approved' AND e.business_date BETWEEN s.start_date AND s.end_date
        ) current_entries ON s.state <> 'closed'
    """,
}


def upgrade() -> None:
    for name, query in VIEWS.items():
        op.execute(f"CREATE VIEW work.{name} WITH (security_barrier = true) AS {query}")
        op.execute(f"GRANT SELECT ON work.{name} TO acuity_api")


def downgrade() -> None:
    for name in reversed(VIEWS):
        op.execute(f"DROP VIEW work.{name}")
