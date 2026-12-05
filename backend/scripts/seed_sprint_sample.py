"""Seed the "Burndown and Retro Sample" spreadsheet as native sprint data.

Creates one project (GAMWIT) with the spreadsheet's team, an admin, and three sprints:

* MS 225 - closed, 16-27 Nov 2026: the spreadsheet's 44 tickets, bandwidth, leave,
  header days and retro entries, frozen in a close snapshot like a real close.
* MS 226 - active, 30 Nov-11 Dec 2026: half-way through, with blocked, delayed,
  over-estimate, stale, hold, invalid, multi-assignee and unassigned tickets.
* MS 227 - planned, 14-25 Dec 2026: header still editable.

All effort comes from GitHub issue titles (``ST mm/dd HRS burned/est (Name)``) on an
offline repository record; nothing calls GitHub. Run it with the migration login after
``alembic upgrade head``. A marker in ops.settings makes repeated runs a no-op.
"""

import argparse
import os
from datetime import date, datetime, timedelta, timezone
from getpass import getpass
from uuid import UUID, uuid5

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from app.config import Settings
from app.security import hash_password

NAMESPACE = UUID("4c3f8f0e-7d0b-4b8e-9a51-2a6f0e5d9c21")
MARKER = "sprint_sample_ms225_v1"
DEFAULT_ORG = "00000000-0000-4000-8000-000000000001"
IST = timezone(timedelta(hours=5, minutes=30))
JOINED = datetime(2026, 11, 2, 9, tzinfo=IST)
PROJECT_CODE = "GAMWIT-SAMPLE"
REPOSITORY = "sample-org/gamwit"
EMAIL = "{}.sprint-sample@example.test"
GITHUB_BASE = 990_225_000

# key, display name, role
PEOPLE = (
    ("sprint_admin", "Sprint Admin", "ADMIN"),
    ("karthik", "Karthik", "MANAGER"),
    ("renu", "Renu", "EMPLOYEE"),
    ("sayan", "Sayan", "EMPLOYEE"),
    ("sreekanth", "Sreekanth", "EMPLOYEE"),
    ("jai", "Jai", "EMPLOYEE"),
    ("mohan", "Mohan", "EMPLOYEE"),
    ("ajit", "Ajit", "EMPLOYEE"),
    ("monika", "Monika", "EMPLOYEE"),
    ("kushal", "Kushal", "EMPLOYEE"),
    ("lipika", "Lipika", "EMPLOYEE"),
    ("harsha", "Harsha", "EMPLOYEE"),
)
TEAM = [key for key, _, role in PEOPLE if role != "ADMIN"]
NAMES = {key: name for key, name, _ in PEOPLE}
HEADER = {
    "working_days": 10,
    "holidays": 0,
    "activity_days": {"others": 0, "estimation": 0.5, "release": 0.5, "pr": 1.5, "training": 0.5},
}
# bandwidth %, planned leave days, unplanned leave days (spreadsheet rows 3-5)
PLANS = {
    "ms225": {
        "sayan": (90, 0, 0),
        "jai": (100, 2, 0),
        "mohan": (100, 0, 1),
        "ajit": (50, 0, 0),
        "monika": (0, 0, 0),
        "kushal": (50, 0, 0),
        "lipika": (37.5, 3, 0),
        "harsha": (37.5, 0, 0),
    },
    "ms226": {
        "sayan": (90, 0, 0),
        "jai": (100, 1, 0),
        "mohan": (100, 0, 1),
        "ajit": (50, 0, 0),
        "monika": (0, 0, 0),
        "kushal": (50, 0, 0),
        "lipika": (37.5, 2, 0),
        "harsha": (37.5, 0, 0),
    },
}

# category, title, status, owners [(person, estimated h, burned h)], issue number, extra labels
MS225 = (
    ("BE", "Bug: Update the flow for three B2C files are missing in databricks", "done", [("mohan", 8, 8)], 6628, ()),
    ("BE", "BE: Hold Percentage Model execution failed for prod", "done", [("mohan", 6, 6)], 6720, ("invalid",)),
    ("CLI", "CLI : Data Validation for GE-Grand Casineo Baden", "in_progress", [("karthik", 12, 8), ("mohan", 1, 1)], 6743, ()),
    ("BE", "DA: Store Actual values on LTV model training", "done", [("mohan", 4, 4)], 6735, ()),
    ("BE", "BE: While selecting active model ignore Archived", "in_progress", [("mohan", 4, 3), ("harsha", 4, 2)], 6734, ()),
    ("BE", "BE: Some script still expecting vertica_python package", "done", [("mohan", 1, 1), ("lipika", 6, 6)], 6733, ()),
    ("BE", "BE : Adding errors for Databricks job failures to My SQL error_log table", "in_progress", [("mohan", 10, 1)], 6667, ()),
    ("BE", "BE : [UNBOUND_SQL_PARAMETER] _156 during incremental data validation finalize", "done", [("mohan", 6, 6)], 6760, ()),
    ("BE", "BE : Model_Feature_Drift table in databricks should store only allowed values ( decimal ) not null", "done", [("mohan", 10, 11)], 6768, ("invalid",)),
    ("BE", "Admin : Switch the Databricks Jobs used in Dev Environment to the Terraform Jobs", "in_progress", [("mohan", 6, 6)], 6766, ()),
    ("BE", "Create drift , feature engineering tables in Mysql from Java", "done", [("renu", 5, 3)], 6806, ()),
    ("Others", "Hotfix for ticket #6704", "done", [("renu", 1, 1)], 6786, ()),
    ("BE", "Stop the data-drift email from retrying the Databricks query when a drift score is null", "done", [("renu", 8, 8)], 6769, ()),
    ("BE", "Signup sales email fails before it is sent", "done", [("renu", 8, 8)], 6741, ()),
    ("BE", "Resolve the VAPT Scan Vulnerabilities for GAMWIT", "done", [("renu", 6, 5), ("jai", 8, 7)], 6694, ()),
    ("FE", "Identify Databricks Connections in GAMWIT Application UI", "done", [("renu", 4, 4), ("karthik", 6, 6), ("jai", 5, 3)], 6672, ()),
    ("FE", "New wesbite sync for Test Environement", "done", [("renu", 2, 1)], 6697, ()),
    ("BE", "Optimize Model Execution Results RetrievaL on the Model Execution Page for all Models", "in_progress", [("renu", 25, 20)], 6780, ()),
    ("BE", "Disable the alerts cron so it stops opening the Databricks warehouse", "done", [("renu", 4, 4)], 6811, ()),
    ("BE", "Fix DI Analysis Report", "done", [("lipika", 5, 9), ("jai", 5, 2)], 6661, ()),
    ("FE", "Dev download sample file is not working", "done", [("harsha", 2, 2)], 6711, ()),
    ("BE", "Save details to Client table only after validating the client_id with user_id instead of fetching from url", "done", [("harsha", 8, 7)], 6748, ()),
    ("Test", "T: Post release general testing on Test (V2.3)", "done", [("sreekanth", 15, 15), ("jai", 5, 5)], 6758, ()),
    ("Test", "T: Post release general testing on Prod (V1.21)", "done", [("sreekanth", 12, 12)], 6747, ()),
    ("Test", "T: Testing Milestone_225 tickets in test environment", "done", [("sreekanth", 20, 20)], 6746, ()),
    ("Test", "Automation: Normal Flow - Frontend Support for Model Creation", "in_progress", [("sreekanth", 12, 12)], 6164, ()),
    ("BE", "Update BA Scripts to upload 4 Risk segment", "done", [("sayan", 3, 3)], 6795, ()),
    ("BE", "Optimize feature engg row insert", "done", [("sayan", 5, 3), ("karthik", 3, 3)], 6785, ()),
    ("BE", "Refresh the Databricks SQL token after model tuning", "done", [("sayan", 2, 2)], 6774, ()),
    ("BE", "Combine all the databricks write Operation in one connection for all models", "done", [("sayan", 6, 4)], 6771, ()),
    ("CLI", "Retrain LTV and EVIP for Casineo with 60 PP", "done", [("sayan", 18, 21)], 6740, ()),
    ("BE", "Model Training Enhancement based on Casineo training learnings", "done", [("sayan", 18, 12)], 6731, ()),
    ("Admin", "Explore and Test the GPU Machine ML Load to Databricks with Prod Vertica Data - part 2", "done", [("sayan", 15, 15)], 6077, ()),
    ("BE", "Enhancements to Client Onboarding Scripts for GCB", "done", [("karthik", 6, 6)], 6784, ()),
    ("BE", "Recommedation Engine Model Execution stucked at analytics", "done", [("karthik", 6, 6)], 6789, ()),
    ("Admin", "Update MySQL DB credentials in Dev and Test", "done", [("karthik", 3, 3)], 6793, ()),
    ("BE", "Update RG Execution Script to include 'No Risk' rows in Prediction.csv", "done", [("karthik", 2, 2)], 6794, ()),
    ("BE", "Config Path needs to be updated to old location in V2.2x tag", "done", [("karthik", 2, 2)], 6770, ()),
    ("BE", "MySQL Connection error in DI, DE and M1 jobs", "done", [("karthik", 4, 4)], 6762, ()),
    ("BE", "Optimize Drift Field Retrieval: Explore and Implement fetching the drift_YN field on the Model Page from MySQL instead of Databricks.", "in_progress", [("karthik", 12, 10)], 6781, ()),
    ("BE", "Data Migration for Drift and Feature Engineering Tables", "in_progress", [("karthik", 10, 6)], 6805, ()),
    ("Dash", "Publish all the Dashboards with Updated Service Principal", "done", [("jai", 12, 12)], 6792, ()),
    ("Dash", "Fix Heatmap in Casino Floor Management Dashboard", "done", [("jai", 4, 4)], 6739, ()),
    ("Dash", "Upgrade tableau to 2025.3.11 version to resolve the security issues", "done", [("jai", 10, 8)], 6726, ()),
)

# As above, plus the GitHub "last updated" day in December and an optional due date.
MS226 = (
    ("BE", "BE : Adding errors for Databricks job failures to My SQL error_log table - part 2", "in_progress", [("mohan", 8, 5)], 6831, (), 4, None),
    ("Admin", "Admin : Clean up Dev Databricks jobs after the Terraform switch", "in_progress", [("mohan", 6, 4)], 6832, (), 4, None),
    ("CLI", "CLI : GE-Grand Casineo Baden data validation follow-up", "blocked", [("karthik", 6, 2), ("mohan", 2, 1)], 6833, ("blocked",), 3, None),
    ("BE", "BE: Paginate Model Execution Results on the Model Execution Page", "in_progress", [("renu", 12, 9)], 6834, (), 4, None),
    ("BE", "BE: Fetch drift_YN for the Model Page from MySQL", "in_progress", [("karthik", 8, 6)], 6835, (), 4, None),
    ("BE", "BE: Run the Drift and Feature Engineering data migration on Prod", "open", [("karthik", 6, 0)], 6836, (), 2, date(2026, 12, 3)),
    ("Test", "Automation: Normal Flow - Frontend Support for Model Creation (finish)", "in_progress", [("sreekanth", 10, 4)], 6837, (), 1, None),
    ("Test", "T: Post release general testing on Test (V2.4)", "done", [("sreekanth", 8, 8), ("jai", 4, 4)], 6838, (), 3, None),
    ("Test", "T: Testing Milestone_226 tickets in test environment", "in_progress", [("sreekanth", 20, 10)], 6839, (), 4, None),
    ("BE", "BE: Store feature drift thresholds per model", "in_progress", [("sayan", 10, 12)], 6840, (), 4, None),
    ("CLI", "CLI : Retrain RG model for Casineo with Q4 data", "in_progress", [("sayan", 16, 9)], 6841, (), 4, date(2026, 12, 4)),
    ("Admin", "Admin : Explore the GPU Machine ML Load to Databricks - part 3", "open", [("sayan", 12, 0)], 6842, (), 1, None),
    ("Dash", "Dash: Add drift trend panel to the Model Monitoring Dashboard", "in_progress", [("jai", 10, 6)], 6843, (), 4, None),
    ("Dash", "Dash: Tableau extract refresh failures on Prod", "done", [("jai", 4, 3)], 6844, (), 2, None),
    ("FE", "FE: Show Databricks connection status on the Settings page", "in_progress", [("renu", 6, 3), ("harsha", 4, 2)], 6845, (), 4, None),
    ("FE", "FE: Download sample file for the new model types", "done", [("harsha", 3, 3)], 6846, (), 3, None),
    ("BE", "BE: Validate client_id on the onboarding API", "in_progress", [("lipika", 6, 4)], 6847, (), 2, None),
    ("Others", "Hotfix for ticket #6812", "done", [("renu", 2, 2)], 6848, (), 1, None),
    ("BE", "BE: Hold Percentage Model weekly execution", "open", [("mohan", 6, 0)], 6849, ("hold",), 2, None),
    ("BE", "Bug: Duplicate rows in the B2C file load", "done", [("mohan", 4, 2)], 6850, ("invalid",), 2, None),
    ("Design", "Design: Model comparison view mock-ups", "in_progress", [("kushal", 8, 5)], 6851, (), 4, None),
    ("Admin", "Admin : Automate the Nginx config backup to S3", "in_progress", [("ajit", 6, 3)], 6852, (), 4, None),
    ("Others", "Set up the GitLeaks pre-commit scan", "open", [], 6853, (), 2, None),
)

MS227 = (
    ("BE", "BE: Archive old model execution results", [("renu", 8, 0)], 6871),
    ("Dash", "Dash: Drift alerts summary tile", [("jai", 6, 0)], 6872),
    ("CLI", "CLI : Onboard the GCB sandbox client", [("sayan", 10, 0)], 6873),
    ("Test", "T: Regression suite for the V2.5 release", [("sreekanth", 16, 0)], 6874),
)

RETRO = {
    "positive": [
        ("sayan", "We now have a custom setup in Prod FE server to experiment as replacement for GPU", None),
        ("sayan", "Model Training Enhancements are done in Production and used which is helping the training process a lot and not affecting production live code", None),
        ("sayan", "Retrained LTV and EVIP for PP 60 for Casineo in a short amount of time", 6740),
        ("karthik", "GE Feedback changes i.e. No Risk data for RG and Risk segmentation of BA has been done in short notice and made live (Sayan, Karthik)", None),
        ("renu", "Resolved VAPT vulnerabilities in dev and test (Renu, Ajit and Jai)", 6694),
        ("renu", "Reduction in databricks cost by fixing drift analysis null capture and Alerts schedular cron (Renu, Ajit)", 6769),
        ("jai", "Tableau Server version upgraded to fixed stable build on both dev/test and prod tableau servers to fix security vulnerability.", 6726),
    ],
    "blocker": [
        ("karthik", "Confusion while testing on Dev server due to multiple copies of the jobs being present. Need to switch to Terraform jobs and clean up the rest", 6766),
        ("renu", "Please take latest develop into feature branches, before switching branches on server", None),
    ],
    "unclosed": [
        ("sreekanth", "Automation: Normal Flow - Frontend Support for Model Creation is still open; PR pending", 6164),
        ("renu", "#6780 Didn't get enough time for the development", 6780),
        ("mohan", "#6667 Focused more on other tickets and still not completely clear on requirements", 6667),
        ("mohan", "#6766 There are some errors while trying to run the jobs so it took longer than expected", 6766),
        ("karthik", "#6743 Haven't received response from Gamanza team on Data Validation queries yet", 6743),
        ("karthik", "#6781 Development started towards the end of the sprint", 6781),
        ("karthik", "#6805 Development started towards the end of the sprint", 6805),
    ],
    "previous_bug": [
        ("sreekanth", "BE : [UNBOUND_SQL_PARAMETER] _156 during incremental data validation finalize", 6760),
        ("sreekanth", "BE : Recommedation Engine Model Execution stucked at analytics", 6789),
        ("jai", "Dash: Fix Heatmap in Casino Floor Management Dashboard (Resolved)", 6739),
    ],
    "improvement": [("karthik", "Reduce the databricks cost.", None)],
}
# title, owner, done
ACTIONS = (
    ("Checklist before removing a server from the cloud provider to avoid any key compromise", "ajit", False),
    ("Preventive steps to avoid this incident on the current E2E and Hetzner servers", "ajit", False),
    ("(GitLeaks) Scan the code before the commit to avoid committing credentials and secret keys", "monika", False),
    ("Nginx config backup to S3", "ajit", True),
    ("Take latest develop into feature branches before switching branches on the server", "renu", True),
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


def hrs(value: float) -> str:
    return f"{value:02d}" if float(value).is_integer() else str(value)


def github_title(title: str, owners, start: date) -> str:
    if not owners:
        return title
    pairs = (
        f"{hrs(burned)}/{hrs(est)}" if len(owners) == 1 else f"{hrs(burned)}/{hrs(est)} ({NAMES[who]})"
        for who, est, burned in owners
    )
    return f"{title} ST {start:%m/%d} HRS {' '.join(pairs)}"


def working_days(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def seed(conn, password: str) -> dict[str, int]:
    if len(password) < 12:
        raise ValueError("The sample password must contain at least 12 characters")
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (867530927,))
    if conn.execute(
        "SELECT 1 FROM ops.settings WHERE kind='company' AND setting_key=%s", (MARKER,)
    ).fetchone():
        return summary(conn)
    if conn.execute(
        "SELECT 1 FROM people.users WHERE email LIKE %s LIMIT 1", (EMAIL.format("%"),)
    ).fetchone() or conn.execute(
        "SELECT 1 FROM people.projects WHERE code=%s", (PROJECT_CODE,)
    ).fetchone():
        raise ValueError("A partial or conflicting sprint sample exists; no rows were written")
    ids = [GITHUB_BASE + i for i in range(len(TEAM))]
    if conn.execute(
        "SELECT 1 FROM integration.github_users WHERE github_id=ANY(%s)", (ids,)
    ).fetchone():
        raise ValueError("Sample GitHub ids are already linked to other users")

    organisation = conn.execute(
        """SELECT organisation_id FROM people.roles WHERE code='MANAGER'
           ORDER BY organisation_id=%s::uuid DESC, organisation_id LIMIT 1""",
        (DEFAULT_ORG,),
    ).fetchone()[0]
    password_hash = hash_password(password)
    users = {}
    for key, name, _role in PEOPLE:
        users[key] = insert(
            conn,
            "people.users",
            key,
            employee_no=f"SPRINT-{key.upper()}",
            email=EMAIL.format(key),
            display_name=name,
            status="active",
            password_hash=password_hash,
            organisation_id=organisation,
        )
    admin = users["sprint_admin"]
    for key, _name, role in PEOPLE:
        conn.execute(
            """INSERT INTO people.user_roles (id,user_id,role_id,assigned_by,valid_from,organisation_id)
               SELECT %s,%s,id,%s,%s,%s FROM people.roles WHERE code=%s AND organisation_id=%s""",
            (uid(f"role:{key}"), users[key], admin, JOINED, organisation, role, organisation),
        )
    department = insert(
        conn,
        "people.org_units",
        "department",
        kind="department",
        code=f"{PROJECT_CODE}-DEPT",
        name="GAMWIT Delivery",
        status="active",
        organisation_id=organisation,
    )
    project = insert(
        conn,
        "people.projects",
        "project",
        department_id=department,
        code=PROJECT_CODE,
        name="GAMWIT",
        status="active",
        timezone="Asia/Kolkata",
        organisation_id=organisation,
    )
    for key in TEAM:
        insert(
            conn,
            "people.memberships",
            f"department:{key}",
            user_id=users[key],
            unit_id=department,
            unit_kind="department",
            role="member",
            valid_from=JOINED,
            actor_id=admin,
            organisation_id=organisation,
        )
        insert(
            conn,
            "people.memberships",
            f"project:{key}",
            user_id=users[key],
            project_id=project,
            role="manager" if key == "karthik" else "member",
            valid_from=JOINED,
            actor_id=admin,
            organisation_id=organisation,
        )
    for index, key in enumerate(TEAM):
        conn.execute(
            "INSERT INTO integration.github_users (user_id,github_id,login) VALUES (%s,%s,%s)",
            (users[key], GITHUB_BASE + index, f"{key}-gamwit"),
        )
    accounts = {
        key: {"id": GITHUB_BASE + index, "login": f"{key}-gamwit"} for index, key in enumerate(TEAM)
    }

    # Offline repository: no credential, polling or outbound writes.
    connection = insert(
        conn,
        "integration.connections",
        "github",
        provider="github",
        account_key="sprint-sample:gamwit",
        secret_ref="demo://sprint-sample",
        state="active",
        sync_config={
            "poll_enabled": False,
            "write_enabled": False,
            "creator_id": str(admin),
            "demo": True,
        },
    )
    repository = insert(
        conn,
        "integration.external_records",
        "repository",
        connection_id=connection,
        kind="repository",
        external_id="990225001",
        project_id=project,
        title=REPOSITORY,
        state="active",
        synced_at=JOINED,
        data={"full_name": REPOSITORY, "demo": True},
    )
    insert(
        conn,
        "integration.external_links",
        "repository",
        kind="project_repository",
        source_id=repository,
        project_id=project,
    )

    def ticket(sprint_key, sprint_id, start, number, category, title, status, owners, labels,
               updated, due=None, closed=None):
        item = insert(
            conn,
            "work.work_items",
            f"{number}",
            project_id=project,
            kind="ticket",
            title=title,
            description=f"GitHub issue #{number} in {REPOSITORY}.",
            status=status,
            severity="high" if status == "blocked" else "normal",
            creator_id=users["karthik"],
            due_date=due,
            closed_at=closed,
            created_at=datetime.combine(start, datetime.min.time(), IST) - timedelta(days=3),
            updated_at=updated,
        )
        for who, _est, _burned in owners:
            insert(
                conn,
                "work.work_assignments",
                f"{number}:{who}",
                item_id=item,
                user_id=users[who],
                assigned_by=users["karthik"],
                valid_from=JOINED,
            )
        estimate = sum(est for _, est, _ in owners) * 60
        insert(
            conn,
            "work.sprint_items",
            f"{sprint_key}:{number}",
            project_id=project,
            sprint_id=sprint_id,
            item_id=item,
            added_at=datetime.combine(start, datetime.min.time(), IST) + timedelta(hours=10),
            initial_minutes=estimate,
            remaining_minutes=max(0, estimate - sum(b for _, _, b in owners) * 60),
        )
        insert(
            conn,
            "integration.external_records",
            f"issue:{number}",
            connection_id=connection,
            kind="issue",
            external_id=str(number),
            parent_id=repository,
            project_id=project,
            item_id=item,
            title=github_title(title, owners, start),
            issue_number=number,
            state="closed" if status == "done" else "open",
            provider_updated_at=updated,
            synced_at=updated,
            sprint_facts={
                "assignees": [accounts[who] for who, _, _ in owners],
                "labels": [category, *labels],
            },
            data={"number": number, "demo": True},
        )
        return {
            "item_id": str(item),
            "title": title,
            "status": status,
            "assignee_ids": [str(users[who]) for who, _, _ in owners],
            "github_owner_ids": [str(users[who]) for who, _, _ in owners],
            "burned": {str(users[who]): burned * 60 for who, _, burned in owners},
            "estimated": estimate,
        }

    def plans(sprint_key, sprint_id):
        for key, (bandwidth, planned, unplanned) in PLANS[sprint_key].items():
            insert(
                conn,
                "work.sprint_member_plans",
                f"{sprint_key}:{key}",
                sprint_id=sprint_id,
                user_id=users[key],
                bandwidth_percent=bandwidth,
                planned_leave_days=planned,
                unplanned_leave_days=unplanned,
                updated_by=users["karthik"],
            )

    def history(sprint_key, sprint_id, days, fractions, tickets, capacity):
        """Daily project snapshots: cumulative burned hours as GitHub titles showed them."""
        estimated = sum(t["estimated"] for t in tickets)
        done = sum(t["status"] == "done" for t in tickets)
        for day, share in zip(days, fractions, strict=True):
            items = []
            for t in tickets:
                burned = {k: round(v * share) for k, v in t["burned"].items()}
                items.append(
                    {
                        "item_id": t["item_id"],
                        "title": t["title"],
                        "status": t["status"],
                        "assignee_ids": t["assignee_ids"],
                        "github_owner_ids": t["github_owner_ids"],
                        "actual_by_user": burned,
                        "actual_minutes": sum(burned.values()),
                    }
                )
            logged = sum(v["actual_minutes"] for v in items)
            insert(
                conn,
                "work.sprint_snapshots",
                f"{sprint_key}:{day}",
                sprint_id=sprint_id,
                business_date=day,
                scope="project",
                revision=1,
                completed_count=round(done * share),
                remaining_minutes=max(0, estimated - logged),
                logged_minutes=logged,
                capacity_minutes=capacity,
                metrics={"item_count": len(tickets), "items": items},
            )

    # MS 225: the spreadsheet sprint, closed with a frozen close snapshot.
    start, end = date(2026, 11, 16), date(2026, 11, 27)
    ms225 = insert(
        conn,
        "work.sprints",
        "ms225",
        project_id=project,
        name="MS 225",
        start_date=start,
        end_date=end,
        state="closed",
        started_at=datetime(2026, 11, 16, 9, tzinfo=IST),
        closed_at=datetime(2026, 11, 27, 19, tzinfo=IST),
        capacity_rules=HEADER,
    )
    plans("ms225", ms225)
    closed_on = datetime(2026, 11, 26, 18, tzinfo=IST)
    old = [
        ticket(
            "ms225", ms225, start, number, category, title, status, owners, labels,
            closed_on - timedelta(hours=index % 7),
            closed=closed_on if status == "done" else None,
        )
        for index, (category, title, status, owners, number, labels) in enumerate(MS225)
    ]
    history(
        "ms225",
        ms225,
        list(working_days(start, end)),
        (0.06, 0.14, 0.24, 0.33, 0.43, 0.55, 0.66, 0.78, 0.9, 1.0),
        old,
        395 * 60,
    )

    from app.relational_work import capture_sprint_snapshot

    capture_sprint_snapshot(conn, {"id": ms225})

    retro_entries = []
    for kind, entries in RETRO.items():
        for index, (who, text, number) in enumerate(entries):
            entry = {
                "id": str(uid(f"retro:{kind}:{index}")),
                "kind": kind,
                "text": text,
                "author_id": str(users[who]),
                "created_at": datetime(2026, 11, 27, 16, index, tzinfo=IST).isoformat(),
            }
            if number:
                entry["item_id"] = str(uid(f"work.work_items:{number}"))
            retro_entries.append(entry)
    for index, (title, _owner, _done) in enumerate(ACTIONS):
        retro_entries.append(
            {"id": str(uid(f"retro:action:{index}")), "kind": "action", "title": title}
        )
    retro = insert(
        conn,
        "work.retrospectives",
        "ms225",
        sprint_id=ms225,
        state="published",
        entries=retro_entries,
        published_at=datetime(2026, 11, 27, 17, tzinfo=IST),
    )
    for index, (title, owner, done) in enumerate(ACTIONS):
        action = insert(
            conn,
            "work.work_items",
            f"action:{index}",
            project_id=project,
            kind="action",
            title=title,
            status="done" if done else "open",
            creator_id=users["karthik"],
            retro_id=retro,
            retro_entry_key=str(uid(f"retro:action:{index}")),
            due_date=date(2026, 12, 11),
            closed_at=datetime(2026, 12, 3, 12, tzinfo=IST) if done else None,
        )
        insert(
            conn,
            "work.work_assignments",
            f"action:{index}",
            item_id=action,
            user_id=users[owner],
            assigned_by=users["karthik"],
            valid_from=datetime(2026, 11, 27, 17, tzinfo=IST),
        )

    # MS 226: active, half-way through on Friday 4 December.
    start, end = date(2026, 11, 30), date(2026, 12, 11)
    ms226 = insert(
        conn,
        "work.sprints",
        "ms226",
        project_id=project,
        name="MS 226",
        start_date=start,
        end_date=end,
        state="active",
        started_at=datetime(2026, 11, 30, 9, tzinfo=IST),
        capacity_rules=HEADER,
    )
    plans("ms226", ms226)
    current = [
        ticket(
            "ms226", ms226, start, number, category, title, status, owners, labels,
            datetime(2026, 12, day, 11 + index % 6, tzinfo=IST),
            due=due,
            closed=datetime(2026, 12, day, 17, tzinfo=IST) if status == "done" else None,
        )
        for index, (category, title, status, owners, number, labels, day, due) in enumerate(MS226)
    ]
    history(
        "ms226",
        ms226,
        list(working_days(start, date(2026, 12, 4))),
        (0.18, 0.38, 0.58, 0.78, 1.0),
        current,
        406 * 60,
    )

    # MS 227: planned, so admins and managers can still edit the header.
    start = date(2026, 12, 14)
    ms227 = insert(
        conn,
        "work.sprints",
        "ms227",
        project_id=project,
        name="MS 227",
        start_date=start,
        end_date=date(2026, 12, 25),
        state="planned",
        capacity_rules=HEADER | {"holidays": 1},
    )
    for category, title, owners, number in MS227:
        ticket(
            "ms227", ms227, start, number, category, title, "open", owners, (),
            datetime(2026, 12, 4, 15, tzinfo=IST),
        )

    insert(
        conn,
        "ops.settings",
        MARKER,
        kind="company",
        setting_key=MARKER,
        revision=1,
        state="active",
        config={"demo": True, "source": "Burndown and Retro Sample.xlsx", "project": PROJECT_CODE},
    )
    return summary(conn)


def summary(conn) -> dict[str, int]:
    project = "(SELECT id FROM people.projects WHERE code=%s)"
    queries = {
        "users": ("SELECT count(*) FROM people.users WHERE email LIKE %s", (EMAIL.format("%"),)),
        "sprints": (f"SELECT count(*) FROM work.sprints WHERE project_id={project}", (PROJECT_CODE,)),
        "tickets": (
            f"SELECT count(*) FROM work.work_items WHERE kind='ticket' AND project_id={project}",
            (PROJECT_CODE,),
        ),
        "github_issues": (
            f"SELECT count(*) FROM integration.external_records WHERE kind='issue' AND project_id={project}",
            (PROJECT_CODE,),
        ),
        "retro_actions": (
            f"SELECT count(*) FROM work.work_items WHERE kind='action' AND project_id={project}",
            (PROJECT_CODE,),
        ),
    }
    return {key: conn.execute(q, args).fetchone()[0] for key, (q, args) in queries.items()}


EXPECTED = {"users": 12, "sprints": 3, "tickets": 71, "github_issues": 71, "retro_actions": 5}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Commit the sprint sample")
    args = parser.parse_args()
    settings = Settings()
    if not settings.database_url:
        parser.error("Set DATABASE_URL to the PostgreSQL migration connection")
    with psycopg.connect(settings.database_url, connect_timeout=5) as conn:
        if args.apply:
            if conn.execute("SELECT current_user").fetchone()[0] != "acuity_migrate":
                parser.error("Use the acuity_migrate login to seed all native tables")
            password = (
                os.environ.get("SPRINT_SAMPLE_PASSWORD")
                or os.environ.get("DEMO_PASSWORD")
                or getpass("Password for the sample users (12+ characters): ")
            )
            existed = bool(
                conn.execute(
                    "SELECT 1 FROM ops.settings WHERE kind='company' AND setting_key=%s",
                    (MARKER,),
                ).fetchone()
            )
            result = seed(conn, password)
            if not existed and result != EXPECTED:
                raise ValueError(f"Unexpected sample counts; transaction rolled back: {result}")
        else:
            result = summary(conn)
    print("Sprint sample:", result)
    if not args.apply:
        print("Read only. Pass --apply with the migration login to load the sample.")


if __name__ == "__main__":
    main()
