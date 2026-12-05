"""Seed a self-contained, offline /api/v2 walkthrough in PostgreSQL.

Run with the migration login on a disposable development database. All writes
are committed together; a marker makes repeated runs leave user edits intact.
"""

import argparse
import os
from datetime import UTC, datetime, timedelta, timezone
from getpass import getpass
from uuid import UUID, uuid5

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from app.config import Settings
from app.security import hash_password

NAMESPACE = UUID("96689e12-d10b-4ab6-a510-e8fb72817ae6")
MARKER = "native_demo_10_users_v1"
START = datetime(2026, 11, 1, 9, tzinfo=timezone(timedelta(hours=5, minutes=30)))
PEOPLE = (
    ("admin", "Alex Morgan", "ADMIN", None),
    ("manager_nova", "Priya Shah", "MANAGER", "nova"),
    ("manager_atlas", "Daniel Reed", "MANAGER", "atlas"),
    ("mira", "Mira Patel", "EMPLOYEE", "nova"),
    ("leo", "Leo Chen", "EMPLOYEE", "nova"),
    ("sam", "Sam Rivera", "EMPLOYEE", "nova"),
    ("taylor", "Taylor Brooks", "EMPLOYEE", "nova"),
    ("jordan", "Jordan Lee", "EMPLOYEE", "atlas"),
    ("avery", "Avery Singh", "EMPLOYEE", "atlas"),
    ("casey", "Casey Kim", "EMPLOYEE", "atlas"),
)
PROJECTS = {
    "nova": ("DEMO-NOVA", "Nova Commerce", "manager_nova", "demo/nova-commerce"),
    "atlas": ("DEMO-ATLAS", "Atlas Operations", "manager_atlas", "demo/atlas-operations"),
}
TITLES = {
    "nova": (
        "Design storefront navigation",
        "Build product catalog",
        "Add cart persistence",
        "Implement checkout validation",
        "Improve search results",
        "Fix mobile menu",
        "Write checkout tests",
        "Prepare release notes",
        "Review accessibility",
    ),
    "atlas": (
        "Map onboarding workflow",
        "Add approval routing",
        "Build reporting dashboard",
        "Document support process",
        "Fix export formatting",
        "Review access controls",
        "Prepare operations handoff",
        "Add audit filters",
        "Test notification delivery",
    ),
}
STATUSES = (
    "done",
    "in_progress",
    "blocked",
    "open",
    "in_progress",
    "done",
    "open",
    "cancelled",
    "open",
)


def uid(key: str) -> UUID:
    return uuid5(NAMESPACE, key)


def insert(conn, table: str, key: str, **values) -> UUID:
    """Insert a row with a stable ID; JSON values are adapted explicitly."""
    row_id = uid(f"{table}:{key}")
    columns = ("id", *values)
    args = (row_id, *(Jsonb(v) if isinstance(v, (dict, list)) else v for v in values.values()))
    schema, name = table.split(".")
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(schema, name),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
    )
    conn.execute(query, args)
    return row_id


def seed(conn, password: str) -> dict[str, int]:
    if len(password) < 12:
        raise ValueError("Demo password must contain at least 12 characters")
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (867530926,))
    if conn.execute(
        "SELECT 1 FROM ops.settings WHERE kind='company' AND setting_key=%s", (MARKER,)
    ).fetchone():
        return summary(conn)
    # Refuse collisions with somebody else's accounts and demo project codes.
    if (
        conn.execute(
            """SELECT 1 FROM people.users WHERE employee_no LIKE 'DEMO-%'
           OR email LIKE '%.native-demo@example.test' LIMIT 1"""
        ).fetchone()
        or conn.execute(
            "SELECT 1 FROM people.projects WHERE code IN ('DEMO-NOVA','DEMO-ATLAS')"
        ).fetchone()
    ):
        raise ValueError("A partial or conflicting native demo exists; no rows were written")

    password_hash = hash_password(password)
    users = {}
    departments = {}
    projects = {}
    sprints = {}
    mira_transfer = START + timedelta(days=11)
    review_deadline = max(START + timedelta(days=39), datetime.now(UTC) + timedelta(days=14))
    for key, name, role, group in PEOPLE:
        users[key] = insert(
            conn,
            "people.users",
            key,
            employee_no=f"DEMO-{key.upper()}",
            email=f"{key}.native-demo@example.test",
            display_name=name,
            status="active",
            password_hash=password_hash,
        )
    for key, _name, role, _group in PEOPLE:
        conn.execute(
            """INSERT INTO people.user_roles (id,user_id,role_id,assigned_by,valid_from)
               SELECT %s,%s,id,%s,%s FROM people.roles WHERE code=%s""",
            (uid(f"role:{key}"), users[key], users["admin"], START, role),
        )
    for group, (code, name, manager, _repo) in PROJECTS.items():
        departments[group] = insert(
            conn,
            "people.org_units",
            f"department:{group}",
            kind="department",
            code=f"{code}-DEPT",
            name=f"{name} Department",
            status="active",
        )
        projects[group] = insert(
            conn,
            "people.projects",
            group,
            department_id=departments[group],
            code=code,
            name=name,
            status="active",
            timezone="Asia/Kolkata",
        )
        for person, _label, _role, member_group in PEOPLE:
            if member_group != group:
                continue
            joined = mira_transfer if person == "mira" else START
            insert(
                conn,
                "people.memberships",
                f"department:{person}",
                user_id=users[person],
                unit_id=departments[group],
                unit_kind="department",
                role="member",
                valid_from=joined,
                actor_id=users["admin"],
            )
            insert(
                conn,
                "people.memberships",
                f"project:{person}",
                user_id=users[person],
                project_id=projects[group],
                role="manager" if person == manager else "member",
                valid_from=joined,
                actor_id=users["admin"],
            )
        sprints[group] = insert(
            conn,
            "work.sprints",
            f"active:{group}",
            project_id=projects[group],
            name="December delivery sprint",
            start_date="2026-11-30",
            end_date="2026-12-11",
            state="active",
            started_at=START + timedelta(days=29),
            capacity_rules={"daily_minutes": 480},
        )
        old_sprint = insert(
            conn,
            "work.sprints",
            f"closed:{group}",
            project_id=projects[group],
            name="November planning sprint",
            start_date="2026-11-16",
            end_date="2026-11-27",
            state="closed",
            started_at=START + timedelta(days=15),
            closed_at=START + timedelta(days=26),
        )
        insert(
            conn,
            "work.retrospectives",
            group,
            sprint_id=old_sprint,
            state="published",
            entries=[
                {"kind": "went_well", "text": "Clear ownership helped delivery."},
                {"kind": "improve", "text": "Refine estimates earlier."},
            ],
            published_at=START + timedelta(days=26),
        )
        for day, remaining in (("2026-12-01", 2760), ("2026-12-03", 2160), ("2026-12-05", 1560)):
            insert(
                conn,
                "work.sprint_snapshots",
                f"{group}:{day}",
                sprint_id=sprints[group],
                business_date=day,
                scope="project",
                revision=1,
                completed_count=2,
                remaining_minutes=remaining,
                logged_minutes=2880 - remaining,
                capacity_minutes=2400,
                metrics={"item_count": 9},
            )

    # Repo records are intentionally offline: no credential, polling, or outbound sync.
    for group, (_code, _name, manager, repo_name) in PROJECTS.items():
        connection = insert(
            conn,
            "integration.connections",
            group,
            provider="github",
            account_key=f"native-demo:{group}",
            secret_ref=f"demo://{group}",
            state="active",
            sync_config={
                "poll_enabled": False,
                "write_enabled": False,
                "creator_id": str(users["admin"]),
                "demo": True,
            },
        )
        repository = insert(
            conn,
            "integration.external_records",
            f"repo:{group}",
            connection_id=connection,
            kind="repository",
            external_id=str(900000001 if group == "nova" else 900000002),
            project_id=projects[group],
            title=repo_name,
            state="active",
            synced_at=START,
            data={"full_name": repo_name, "demo": True},
        )
        insert(
            conn,
            "integration.external_links",
            f"repo:{group}",
            kind="project_repository",
            source_id=repository,
            project_id=projects[group],
        )
        members = [
            p for p, _, role, member_group in PEOPLE if member_group == group and role == "EMPLOYEE"
        ]
        for index, title in enumerate(TITLES[group], 1):
            status = STATUSES[index - 1]
            assignee = members[(index - 1) % len(members)]
            item = insert(
                conn,
                "work.work_items",
                f"{group}:{index}",
                project_id=projects[group],
                kind="ticket",
                title=title,
                description=f"Demo {group} task {index}: review, implement, and verify the result.",
                status=status,
                severity="high" if status == "blocked" else "normal",
                creator_id=users[manager],
                due_date=f"2026-12-{min(5 + index, 20):02d}",
                closed_at=START + timedelta(days=32) if status in ("done", "cancelled") else None,
            )
            insert(
                conn,
                "work.work_assignments",
                f"{group}:{index}",
                item_id=item,
                user_id=users[assignee],
                assigned_by=users[manager],
                valid_from=START,
            )
            insert(
                conn,
                "work.sprint_items",
                f"{group}:{index}",
                project_id=projects[group],
                sprint_id=sprints[group],
                item_id=item,
                added_at=START + timedelta(days=29),
                initial_minutes=480,
                remaining_minutes=0 if status in ("done", "cancelled") else 240,
            )
            insert(
                conn,
                "work.work_comments",
                f"{group}:{index}",
                item_id=item,
                author_id=users[assignee],
                body="Progress recorded in the demo sprint.",
                posted_at=START + timedelta(days=31),
                source="local",
            )
            entry = insert(
                conn,
                "work.work_entries",
                f"worklog:{group}:{index}",
                kind="worklog",
                user_id=users[assignee],
                project_id=projects[group],
                sprint_id=sprints[group],
                item_id=item,
                business_date="2026-12-03",
                minutes=120,
                state="approved" if index % 3 else "submitted",
                approved_by=users[manager] if index % 3 else None,
                notes=f"Worked on {title.lower()}.",
            )
            insert(
                conn,
                "intelligence.evidence",
                f"{group}:{index}",
                evidence_key=uid(f"evidence-key:{group}:{index}"),
                revision=1,
                employee_id=users[assignee],
                project_id=projects[group],
                sprint_id=sprints[group],
                department_id=departments[group],
                manager_id=users[manager],
                source_kind="work_entry",
                source_id=entry,
                source_revision=1,
                occurred_at=START + timedelta(days=32),
                visibility="private",
                content={"business_date": "2026-12-03", "summary": f"Worked on {title.lower()}."},
            )
            if index == 3:
                insert(
                    conn,
                    "work.work_links",
                    group,
                    item_id=item,
                    related_id=uid(f"work.work_items:{group}:2"),
                    kind="depends_on",
                )
            if index <= 2:
                insert(
                    conn,
                    "integration.external_records",
                    f"issue:{group}:{index}",
                    connection_id=connection,
                    kind="issue",
                    external_id=str(index),
                    parent_id=repository,
                    project_id=projects[group],
                    item_id=item,
                    title=title,
                    state="closed" if status == "done" else "open",
                    synced_at=START,
                    data={"number": index, "demo": True},
                )
        for person in members:
            insert(
                conn,
                "work.work_entries",
                f"checkin:{person}",
                kind="checkin",
                user_id=users[person],
                project_id=projects[group],
                business_date="2026-12-04",
                state="submitted",
                notes="Today: progress on assigned tickets. Next: review and testing.",
            )
            insert(
                conn,
                "ops.notifications",
                person,
                recipient_id=users[person],
                channel="in_app",
                state="unread",
                subject="Demo sprint update",
                content=f"Review your assigned work in {PROJECTS[group][1]}.",
                scheduled_at=START + timedelta(days=33),
                dedupe_key=f"native-demo:{person}:sprint-update",
            )
        insert(
            conn,
            "work.work_entries",
            f"leave:{group}",
            kind="leave",
            user_id=users[members[0]],
            project_id=projects[group],
            sprint_id=sprints[group],
            business_date="2026-12-08",
            minutes=480,
            state="approved",
            approved_by=users[manager],
            notes="Planned leave during demo sprint.",
        )
        insert(
            conn,
            "work.work_entries",
            f"allocation:{group}",
            kind="allocation",
            user_id=users[members[1]],
            project_id=projects[group],
            sprint_id=sprints[group],
            business_date="2026-12-04",
            minutes=360,
            state="approved",
            approved_by=users[manager],
            notes="Demo sprint capacity allocation.",
        )

    insert(
        conn,
        "people.memberships",
        "department:mira:atlas",
        user_id=users["mira"],
        unit_id=departments["atlas"],
        unit_kind="department",
        role="member",
        valid_from=START,
        valid_to=mira_transfer,
        actor_id=users["admin"],
    )
    insert(
        conn,
        "people.memberships",
        "project:mira:atlas",
        user_id=users["mira"],
        project_id=projects["atlas"],
        role="member",
        valid_from=START,
        valid_to=mira_transfer,
        actor_id=users["admin"],
    )

    template = insert(
        conn,
        "review.review_templates",
        "monthly",
        template_key=uid("template:monthly"),
        revision=1,
        name="Demo monthly delivery review",
        state="published",
        published_at=START + timedelta(days=20),
        definition={
            "questions": [
                {
                    "code": "impact",
                    "prompt": "What did you deliver?",
                    "required": True,
                    "scored": False,
                    "weight": 1,
                },
                {
                    "code": "collaboration",
                    "prompt": "How did you collaborate?",
                    "required": True,
                    "scored": True,
                    "weight": 1,
                },
                {
                    "code": "complexity",
                    "prompt": "What made the work complex?",
                    "required": False,
                    "kind": "choice",
                    "options": ["Routine", "Moderate", "High"],
                    "allow_na": True,
                    "section": "Delivery",
                },
                {
                    "code": "peer_reviews",
                    "prompt": "How many peer reviews did you complete?",
                    "required": False,
                    "kind": "number",
                    "minimum": 0,
                    "allow_na": True,
                    "section": "Collaboration",
                },
                {
                    "code": "quality",
                    "prompt": "What did you do to improve quality?",
                    "required": False,
                    "section": "Delivery",
                },
                {
                    "code": "learning",
                    "prompt": "What did you learn or suggest?",
                    "required": False,
                    "section": "Growth",
                },
                {
                    "code": "support",
                    "prompt": "Which demos or support work did you contribute to?",
                    "required": False,
                    "allow_na": True,
                    "section": "Collaboration",
                },
                {
                    "code": "reflection",
                    "prompt": "What would you do differently next month?",
                    "required": False,
                    "section": "Growth",
                },
                {
                    "code": "goals",
                    "prompt": "What is your goal for the next review period?",
                    "required": False,
                    "section": "Growth",
                },
            ]
        },
    )
    cycle = insert(
        conn,
        "review.review_cycles",
        "november",
        kind="monthly",
        name="November 2026 demo review",
        period_start="2026-11-01",
        period_end="2026-11-30",
        deadline=review_deadline,
        template_id=template,
        state="active",
        created_by=users["admin"],
    )
    for person, _name, role, group in PEOPLE:
        if role != "EMPLOYEE":
            continue
        review = insert(
            conn,
            "review.reviews",
            person,
            cycle_id=cycle,
            employee_id=users[person],
            admin_id=users["admin"],
            state="draft",
        )
        feedback_scopes = [(group, "2026-11-01", "2026-11-30")]
        if person == "mira":
            feedback_scopes = [
                ("nova", mira_transfer.date().isoformat(), "2026-11-30"),
                ("atlas", "2026-11-01", (mira_transfer.date() - timedelta(days=1)).isoformat()),
            ]
        for project_group, period_start, period_end in feedback_scopes:
            manager = PROJECTS[project_group][2]
            key = (
                f"feedback:{person}"
                if project_group == group
                else f"feedback:{person}:{project_group}"
            )
            insert(
                conn,
                "review.review_submissions",
                key,
                review_id=review,
                kind="feedback",
                project_id=projects[project_group],
                assignee_id=users[manager],
                period_start=period_start,
                period_end=period_end,
                deadline=review_deadline,
                state="draft",
                revision=1,
            )
        if person in ("mira", "jordan"):
            insert(
                conn,
                "review.review_submissions",
                f"self:{person}",
                review_id=review,
                kind="self",
                project_id=projects[group],
                author_id=users[person],
                period_start="2026-11-01",
                period_end="2026-11-30",
                state="submitted",
                revision=1,
                submitted_at=START + timedelta(days=33),
                answers={
                    "impact": "Delivered assigned sprint work.",
                    "collaboration": "Shared progress and reviewed a teammate's work.",
                },
            )
        insert(
            conn,
            "review.goals",
            person,
            review_id=review,
            employee_id=users[person],
            objective="Finish one priority ticket and share a clear handoff",
            target={"description": "One completed priority ticket with handoff notes"},
            due_date="2026-12-11",
            state="active",
            progress=50,
        )

    insert(
        conn,
        "ops.settings",
        MARKER,
        kind="company",
        setting_key=MARKER,
        revision=1,
        state="active",
        config={"demo": True, "users": 10, "projects": 2, "external_sync": False},
    )
    return summary(conn)


def summary(conn) -> dict[str, int]:
    queries = {
        "users": "SELECT count(*) FROM people.users WHERE employee_no LIKE 'DEMO-%'",
        "projects": "SELECT count(*) FROM people.projects WHERE code IN ('DEMO-NOVA','DEMO-ATLAS')",
        "repositories": "SELECT count(*) FROM integration.connections WHERE account_key LIKE 'native-demo:%'",
        "tickets": "SELECT count(*) FROM work.work_items WHERE project_id IN "
        "(SELECT id FROM people.projects WHERE code IN ('DEMO-NOVA','DEMO-ATLAS'))",
        "reviews": "SELECT count(*) FROM review.reviews WHERE cycle_id=%s",
    }
    return {
        key: (
            conn.execute(query, (uid("review.review_cycles:november"),))
            if key == "reviews"
            else conn.execute(query)
        ).fetchone()[0]
        for key, query in queries.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Commit the demo seed")
    args = parser.parse_args()
    settings = Settings()
    if not settings.database_url:
        parser.error("Set DATABASE_URL to the PostgreSQL migration connection")
    with psycopg.connect(settings.database_url, connect_timeout=5) as conn:
        if args.apply:
            if conn.execute("SELECT current_user").fetchone()[0] != "acuity_migrate":
                parser.error("Use the acuity_migrate login to seed all native tables")
            password = os.environ.get("DEMO_PASSWORD") or getpass("Shared native demo password: ")
            existed = bool(
                conn.execute(
                    "SELECT 1 FROM ops.settings WHERE kind='company' AND setting_key=%s",
                    (MARKER,),
                ).fetchone()
            )
            result = seed(conn, password)
            if not existed and result != {
                "users": 10,
                "projects": 2,
                "repositories": 2,
                "tickets": 18,
                "reviews": 7,
            }:
                raise ValueError(f"Unexpected demo counts; transaction rolled back: {result}")
        else:
            result = summary(conn)
    print("Native demo:", result)
    if not args.apply:
        print("Read only. Pass --apply with the migration login to load the seed.")


if __name__ == "__main__":
    main()
