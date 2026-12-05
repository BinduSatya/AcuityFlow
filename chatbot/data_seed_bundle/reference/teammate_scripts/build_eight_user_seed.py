"""Build the eight-account local walkthrough from the supplied reference seed."""

import copy
import json
from pathlib import Path

from app.store import validate

BASE = Path(__file__).resolve().parents[1]
SOURCE = BASE / "data/seed/acuityflow.json"
TARGET = BASE / "data/seed/acuityflow_demo_8_users.json"
CONTRIBUTORS = ("emp-c1", "emp-c2", "emp-c3", "emp-c4", "emp-c5")
PROJECTS = (("proj-gh", "emp-m1"), ("proj-manual", "emp-m2"))
STAMP = "2026-11-01T09:00:00+05:30"


def build(source: dict) -> dict:
    data = copy.deepcopy(source)
    tables = data["tables"]
    data["metadata"]["credentials"] = (
        "Eight active local accounts. The development-only shared password comes from "
        "DEMO_PASSWORD and is hashed into the runtime at bootstrap."
    )
    data["metadata"]["notes"] = [
        "Eight active accounts: one Admin, two Managers, five Contributors.",
        "Priya manages Nova Demo; Daniel manages Internal Operations.",
        "Each contributor belongs to both projects and has both historical manager mappings.",
        "Provider records remain simulated; all frontend business data comes from this backend seed.",
    ]

    taylor = next(row for row in tables["employees"] if row["id"] == "emp-c4")
    taylor["status"] = "ACTIVE"
    tables["users"].append(
        {
            "id": "user-c4",
            "email": taylor["corporate_email"],
            "password_hash": None,
            "verified_at": STAMP,
            "status": "ACTIVE",
        }
    )
    tables["memberships"].append(
        {
            "id": "mem-c4",
            "organisation_id": "org-demo",
            "user_id": "user-c4",
            "employee_id": "emp-c4",
            "role": "CONTRIBUTOR",
            "status": "ACTIVE",
        }
    )
    tables["invitations"] = [row for row in tables["invitations"] if row["employee_id"] != "emp-c4"]

    # Managers own separate projects. Every contributor can work in both.
    tables["project_memberships"] = [
        row
        for row in tables["project_memberships"]
        if not (row["project_id"] == "proj-manual" and row["employee_id"] == "emp-m1")
    ]
    existing = {(row["project_id"], row["employee_id"]) for row in tables["project_memberships"]}
    for project_id, _manager_id in PROJECTS:
        for employee_id in CONTRIBUTORS:
            if (project_id, employee_id) not in existing:
                tables["project_memberships"].append(
                    {
                        "id": f"pm-{project_id}-{employee_id}",
                        "organisation_id": "org-demo",
                        "project_id": project_id,
                        "employee_id": employee_id,
                        "project_role": "CONTRIBUTOR",
                        "primary_manager": False,
                        "valid_from": STAMP,
                        "valid_to": None,
                    }
                )

    tables["manager_assignments"] = [
        row for row in tables["manager_assignments"] if row["employee_id"] in CONTRIBUTORS
    ]
    existing_managers = {
        (row["employee_id"], row["manager_employee_id"]) for row in tables["manager_assignments"]
    }
    for employee_id in CONTRIBUTORS:
        for _project_id, manager_id in PROJECTS:
            if (employee_id, manager_id) not in existing_managers:
                tables["manager_assignments"].append(
                    {
                        "id": f"ma-{employee_id}-{manager_id}",
                        "organisation_id": "org-demo",
                        "employee_id": employee_id,
                        "manager_employee_id": manager_id,
                        "valid_from": STAMP,
                        "valid_to": None,
                        "primary_flag": manager_id == "emp-m1",
                    }
                )

    # Jordan's newly accessible simulated provider ticket needs a verified identity.
    tables["employee_identities"].append(
        {
            "id": "id-gh-c5",
            "organisation_id": "org-demo",
            "employee_id": "emp-c5",
            "connection_id": "conn-gh",
            "external_user_id": "gh-c5",
            "login": "demo-c5",
            "email": None,
            "verified_by": "emp-admin",
            "verified_at": STAMP,
        }
    )
    tables["ticket_assignments"].append(
        {
            "id": "ta-173-c5",
            "organisation_id": "org-demo",
            "project_ticket_id": "pt-173",
            "employee_id": "emp-c5",
            "assigned_by_employee_id": "emp-m1",
            "assigned_at": "2026-12-01T10:00:00+05:30",
            "ended_at": None,
            "source_event_id": "ev-173-create",
        }
    )

    manual_base = next(row for row in tables["tickets"] if row["id"] == "t-manual-1")
    ticket_names = (
        "Update shared delivery checklist",
        "Review internal access procedure",
        "Prepare support handoff notes",
        "Validate onboarding documentation",
        "Organise release readiness notes",
    )
    for index, (employee_id, title) in enumerate(zip(CONTRIBUTORS, ticket_names), start=2):
        ticket_id, join_id, event_id = (
            f"t-manual-{index}",
            f"pt-manual-{index}",
            f"ev-manual-{index}-create",
        )
        ticket = copy.deepcopy(manual_base)
        ticket.update(
            {
                "id": ticket_id,
                "external_key": f"MAN-{index}",
                "title": title,
                "description": f"Internal Operations task assigned to {employee_id}.",
                "canonical_status": "IN_PROGRESS" if index % 2 == 0 else "TODO",
                "created_at": "2026-12-01T10:00:00+05:30",
                "source_updated_at": "2026-12-02T10:00:00+05:30",
            }
        )
        tables["tickets"].append(ticket)
        tables["project_tickets"].append(
            {
                "id": join_id,
                "organisation_id": "org-demo",
                "project_id": "proj-manual",
                "ticket_id": ticket_id,
                "provider_project_item_id": None,
                "project_fields": {},
            }
        )
        tables["ticket_events"].append(
            {
                "id": event_id,
                "organisation_id": "org-demo",
                "ticket_id": ticket_id,
                "project_ticket_id": join_id,
                "source_event_key": f"manual-{index}-create",
                "actor_employee_id": "emp-m2",
                "event_type": "CREATED",
                "before": None,
                "after": {"status": ticket["canonical_status"]},
                "occurred_at": ticket["created_at"],
                "ingested_at": ticket["created_at"],
            }
        )
        tables["ticket_assignments"].append(
            {
                "id": f"ta-manual-{index}-{employee_id}",
                "organisation_id": "org-demo",
                "project_ticket_id": join_id,
                "employee_id": employee_id,
                "assigned_by_employee_id": "emp-m2",
                "assigned_at": ticket["created_at"],
                "ended_at": None,
                "source_event_id": event_id,
            }
        )

    cycle = copy.deepcopy(next(row for row in tables["review_cycles"] if row["id"] == "cycle-nov"))
    cycle.update(
        {
            "id": "cycle-dec-demo",
            "name": "December cross-project review",
            "period_start": "2026-12-01",
            "period_end": "2026-12-03",
            "submission_start": "2026-12-03",
            "submission_deadline": "2026-12-10",
            "reviewer_deadline": "2026-12-12",
            "approval_deadline": "2026-12-15",
            "state": "ACTIVE",
        }
    )
    tables["review_cycles"].append(cycle)
    for employee_id in CONTRIBUTORS:
        for project_id, manager_id in PROJECTS:
            assignment_id = f"as-dec-{employee_id}-{manager_id}"
            tables["review_assignments"].append(
                {
                    "id": assignment_id,
                    "organisation_id": "org-demo",
                    "cycle_id": cycle["id"],
                    "employee_id": employee_id,
                    "reviewer_id": manager_id,
                    "effective_template_id": cycle["template_id"],
                    "reviewer_weight": 50,
                    "state": "DRAFT",
                }
            )
            tables["review_assignment_projects"].append(
                {
                    "id": f"rap-{assignment_id}",
                    "organisation_id": "org-demo",
                    "assignment_id": assignment_id,
                    "project_id": project_id,
                }
            )
            for form_type, author_id in (("SELF", employee_id), ("MANAGER", manager_id)):
                tables["review_forms"].append(
                    {
                        "id": f"{assignment_id}-{form_type.lower()}",
                        "organisation_id": "org-demo",
                        "assignment_id": assignment_id,
                        "form_type": form_type,
                        "author_id": author_id,
                        "state": "DRAFT",
                        "submitted_at": None,
                        "version": 1,
                        "supersedes_id": None,
                    }
                )
    validate(data)
    return data


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    TARGET.write_text(
        json.dumps(build(source), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(TARGET)


if __name__ == "__main__":
    main()
