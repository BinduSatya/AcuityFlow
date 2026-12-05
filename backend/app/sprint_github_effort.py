"""Parse GitHub title effort and read linked sprint facts."""

import re
from decimal import Decimal

from .relational_work import rows

HOURS = re.compile(r"\bHRS\s+", re.IGNORECASE)
PAIR = re.compile(
    r"\s*(\d{1,5}(?:\.\d{1,2})?)\s*/\s*(\d{1,5}(?:\.\d{1,2})?)(?:\s*\(([^()]{1,100})\))?"
)


def parse_hours(title, assignees, aliases=None):
    marker = HOURS.search(title)
    if not marker:
        return []
    matches = []
    end = marker.end()
    while match := PAIR.match(title, end):
        matches.append(match.groups())
        end = match.end()
    if not matches:
        return []
    aliases = aliases or {}
    claimed = set()
    effort = []
    for burned, estimated, label in matches:
        if label:
            name = label.strip().casefold().lstrip("@")
            candidates = [a for a in assignees if name == a["login"].casefold()]
            if not candidates:
                candidates = [
                    a
                    for a in assignees
                    if name in {part.casefold() for part in aliases.get(a["id"], ())}
                    or name == re.split(r"[-_.]", a["login"].casefold(), maxsplit=1)[0]
                ]
        else:
            candidates = assignees if len(matches) == 1 and len(assignees) == 1 else []
        account = candidates[0] if len(candidates) == 1 else None
        if account and account["id"] in claimed:
            return []
        if account:
            claimed.add(account["id"])
        effort.append(
            {
                "github_id": account["id"] if account else None,
                "login": account["login"] if account else None,
                "label": label.strip() if label else None,
                "burned_minutes": round(Decimal(burned) * 60),
                "estimated_minutes": round(Decimal(estimated) * 60),
            }
        )
    return effort


def attach_github_facts(conn, project_id, items):
    if not items:
        return
    records = rows(
        conn,
        """
        SELECT DISTINCT ON (r.item_id) r.item_id,coalesce(g.title,r.title) AS title,
            r.issue_number,r.provider_updated_at,r.sprint_facts,
            r.connection_id,repo.title AS repository
        FROM integration.external_records r
        LEFT JOIN work.work_items w ON w.id=r.item_id
        LEFT JOIN integration.github_items g ON g.id=w.github_item_id
        LEFT JOIN integration.external_records repo ON repo.id=r.parent_id AND repo.kind='repository'
        WHERE r.project_id=%s AND r.kind='issue' AND r.item_id=ANY(%s)
        ORDER BY r.item_id,r.provider_updated_at DESC NULLS LAST,r.id
    """,
        (project_id, [v["item_id"] for v in items]),
    )
    identities = rows(
        conn,
        """
        SELECT github_id, connection_id, user_id, display_name FROM work.v_sprint_github_identities
        WHERE project_id=%s
    """,
        (project_id,),
    )
    by_item = {record["item_id"]: record for record in records}
    for item in items:
        record = by_item.get(item["item_id"])
        if not record:
            continue
        facts = record["sprint_facts"]
        assignees = facts.get("assignees", [])
        verified = {}
        aliases = {}
        for account in assignees:
            candidates = [
                i
                for i in identities
                if i["github_id"] == str(account["id"])
                and (i["connection_id"] is None or i["connection_id"] == record["connection_id"])
            ]
            if len({person["user_id"] for person in candidates}) == 1:
                person = candidates[0]
                verified[account["id"]] = person["user_id"]
                names = person["display_name"].split()
                aliases[account["id"]] = [person["display_name"], *names[:1]]
        parsed = parse_hours(record["title"] or "", assignees, aliases)
        item["provider_updated_at"] = record["provider_updated_at"]
        item["github_issue_number"] = record["issue_number"]
        item["github_repository"] = record["repository"]
        item["github_labels"] = facts.get("labels", [])
        item["github_assignees"] = [a["login"] for a in assignees]
        item["github_owner_ids"] = list(dict.fromkeys(verified.values()))
        if parsed:
            item["title"] = HOURS.split(record["title"], maxsplit=1)[0].rstrip()
            item["github_effort"] = [v | {"user_id": verified.get(v["github_id"])} for v in parsed]
            item["actual_minutes"] = sum(v["burned_minutes"] for v in parsed)
            item["current_estimate_minutes"] = sum(v["estimated_minutes"] for v in parsed)
            item["actual_by_user"] = {
                str(v["user_id"]): v["burned_minutes"]
                for v in item["github_effort"]
                if v["user_id"]
            }
            item["remaining_minutes"] = max(
                0, item["current_estimate_minutes"] - item["actual_minutes"]
            )
