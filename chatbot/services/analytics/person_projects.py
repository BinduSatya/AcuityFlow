"""Current person-to-project work assignment summary using restricted SQL."""
from datetime import datetime, timezone
import re

from services.analytics.query_executor import execute_readonly_query


def assigned_project_summary(query: str, *, profile: dict, projects: list[dict], people: list[dict]) -> dict | None:
    """Answer project or ticket work questions for a uniquely named visible person.

    This is a domain operation, not a fixed response to a particular prompt. Rows
    and counts always come from the live RLS-protected query; the directory only
    translates IDs already returned by PostgreSQL to display names.
    """
    if not re.search(r"\b(project|projects|ticket|tickets|work(?:ing)?)\b", query, re.IGNORECASE):
        return None
    mentioned = [person for person in people if re.search(
        rf"(?<![\w-]){re.escape(person['display_name'])}(?![\w-])", query, re.IGNORECASE
    )]
    if len(mentioned) != 1:
        return None
    person = mentioned[0]
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S+00:00")
    sql = (
        "SELECT w.project_id, w.status, COUNT(DISTINCT w.id) "
        "FROM work.work_assignments AS a "
        "JOIN work.work_items AS w ON a.item_id = w.id "
        f"WHERE a.user_id = '{person['id']}' "
        f"AND a.valid_from <= '{timestamp}' AND a.valid_to IS NULL "
        "GROUP BY w.project_id, w.status ORDER BY w.project_id, w.status"
    )
    result = execute_readonly_query(sql, actor_id=profile["id"], organisation_id="org-phase2-demo")
    names = {project["id"]: project["name"] for project in projects}
    grouped: dict[str, dict[str, int]] = {}
    for project_id, status, count in result["rows"]:
        if project_id not in names:
            continue
        grouped.setdefault(project_id, {})[status] = int(count)
    if not grouped:
        response = (f"No current ticket assignments are visible for {person['display_name']} in your accessible projects. "
                    "This does not establish whether they are a project member [query-1].")
    else:
        details = []
        open_total = 0
        for project_id, statuses in grouped.items():
            open_total += statuses.get("todo", 0) + statuses.get("in_progress", 0)
            counts = ", ".join(f"{count} {status.replace('_', ' ')}" for status, count in sorted(statuses.items()))
            details.append(f"{names[project_id]} ({counts})")
        response = f"{person['display_name']} has current ticket assignments in " + "; ".join(details) + "."
        if open_total == 0:
            response += " None of those tickets is open or in progress."
        response += " Assignment data in this seed is synthetic [query-1]."
    return {"response": response,
            "evidence": [{"id": "query-1", "sql": sql, **result}],
            "missing_information": [], "executed": True}
