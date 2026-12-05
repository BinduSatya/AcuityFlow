"""Read scoped issue, pull request, and appraisal facts for Google Chat."""

import re

import httpx
from fastapi import HTTPException, Request

from .chat_bedrock import ChatLookup
from .chat_clarification import AmbiguousEmployee
from .config import Settings
from .relational_identity_routes import native_pool

LIMIT = 12
PROJECTS = """
    WITH visible_projects AS (
        SELECT p.id, p.name, viewer.id AS viewer_id
        FROM people.users viewer
        JOIN people.memberships m ON m.user_id = viewer.id
          AND tstzrange(m.valid_from, m.valid_to, '[)') @> transaction_timestamp()
        JOIN people.projects p ON p.id = m.project_id AND p.status = 'active'
        WHERE lower(viewer.email) = %(email)s AND viewer.status = 'active'
          AND people.has_permission(viewer.id, 'work.read')
          AND (%(project)s::text IS NULL OR lower(p.name) = %(project)s
               OR lower(p.code) = %(project)s)
          AND (
              (m.role = 'manager' AND people.has_role(viewer.id, 'MANAGER', now()))
              OR (NOT %(manager_only)s AND NOT people.has_role(viewer.id, 'MANAGER', now()))
          )
    )
"""


def _params(email: str, lookup: ChatLookup, *, manager_only: bool = False) -> dict:
    return {
        "email": email,
        "project": lookup.project.lower() if lookup.project else None,
        "employee": lookup.employee.lower() if lookup.employee else None,
        "search": lookup.search.lower() if lookup.search else None,
        "number": lookup.number,
        "status": lookup.status,
        "manager_only": manager_only,
        "limit": LIMIT,
    }


def _label(value: str) -> str:
    return " ".join(value.split())[:160].replace("<", "‹").replace(">", "›")


def project_issues(request: Request, config: Settings, email: str, lookup: ChatLookup) -> str:
    params = _params(email, lookup, manager_only=True)
    with native_pool(request).connection() as conn:
        if lookup.employee:
            matches = conn.execute(
                PROJECTS
                + """
                SELECT DISTINCT u.display_name, u.email
                FROM visible_projects p JOIN people.memberships m ON m.project_id=p.id
                  AND m.role='member' AND tstzrange(m.valid_from, m.valid_to, '[)') @> now()
                JOIN people.users u ON u.id=m.user_id AND u.status='active'
                WHERE %(employee)s IN (lower(u.email), lower(u.display_name),
                      split_part(lower(trim(u.display_name)), ' ', 1))
                ORDER BY u.display_name, u.email LIMIT %(limit)s
                """,
                params,
            ).fetchall()
            if len(matches) > 1:
                raise AmbiguousEmployee([(name, address) for name, address in matches if address])
        issues = conn.execute(
            PROJECTS
            + """
            SELECT i.id, i.title, i.status, p.name, i.due_date, count(*) OVER ()
            FROM visible_projects p JOIN work.work_items i ON i.project_id = p.id
            WHERE i.kind = 'ticket'
              AND (%(status)s = 'all' OR (CASE WHEN i.status IN ('done', 'cancelled')
                    THEN 'closed' ELSE 'open' END) = %(status)s)
              AND (%(search)s::text IS NULL OR strpos(lower(i.title), %(search)s) > 0)
              AND (%(number)s::bigint IS NULL OR EXISTS (
                  SELECT FROM integration.external_records x WHERE x.item_id = i.id
                    AND x.project_id = p.id AND x.kind = 'issue' AND x.issue_number = %(number)s
              ))
              AND (%(employee)s::text IS NULL OR EXISTS (
                  SELECT FROM work.work_assignments a
                  JOIN people.users u ON u.id = a.user_id AND u.status = 'active'
                  JOIN people.memberships m ON m.user_id = u.id AND m.project_id = p.id
                    AND tstzrange(m.valid_from, m.valid_to, '[)') @> now()
                  WHERE a.item_id = i.id AND tstzrange(a.valid_from, a.valid_to, '[)') @> now()
                    AND %(employee)s IN (lower(u.email), lower(u.display_name),
                        split_part(lower(trim(u.display_name)), ' ', 1))
              ))
            ORDER BY i.due_date NULLS LAST, i.updated_at DESC, i.id LIMIT %(limit)s
            """,
            params,
        ).fetchall()
    if not issues:
        return "No matching issues were found in projects you currently lead."
    origin = config.frontend_origin.rstrip("/")
    lines = [f"Showing {len(issues)} of {issues[0][-1]} matching project issues."]
    for item_id, title, state, project, deadline, _ in issues:
        due = f", due {deadline}" if deadline else ""
        lines.append(
            f"{_label(title)} | {_label(project)} | {state}{due} | {origin}/#/work-items/{item_id}"
        )
    return "\n".join(lines)


def review_status(request: Request, email: str, lookup: ChatLookup) -> str:
    with native_pool(request).connection() as conn:
        reviews = conn.execute(
            PROJECTS
            + """
            SELECT employee.id, employee.display_name, employee.email,
                   c.name, p.name, f.state, coalesce(f.deadline, c.deadline)
            FROM visible_projects p
            JOIN review.review_submissions f ON f.project_id=p.id AND f.kind='feedback'
            JOIN review.reviews r ON r.id=f.review_id
            JOIN review.review_cycles c ON c.id=r.cycle_id
            JOIN people.users employee ON employee.id=r.employee_id AND employee.status='active'
            WHERE (CASE WHEN %(own)s THEN r.employee_id=p.viewer_id
                        ELSE (f.assignee_id=p.viewer_id OR r.employee_id=p.viewer_id) END)
              AND people.has_permission(p.viewer_id,'review.read')
              AND (%(employee)s::text IS NULL OR %(employee)s IN (
                   lower(employee.display_name), lower(employee.email),
                   split_part(lower(trim(employee.display_name)), ' ', 1)))
              AND (%(status)s IN ('all','open') OR
                   (%(status)s='pending' AND f.state='draft' AND c.state='active') OR
                   (%(status)s IN ('closed','submitted') AND f.state='submitted'))
            ORDER BY coalesce(f.deadline, c.deadline) DESC, f.id LIMIT %(limit)s
            """,
            {**_params(email, lookup), "own": lookup.own},
        ).fetchall()
    if not reviews:
        return "No matching review feedback is visible in your current project scope."
    if lookup.employee and len({employee_id for employee_id, *_ in reviews}) > 1:
        raise AmbiguousEmployee([(name, address) for _, name, address, *_ in reviews if address])
    return "\n".join(
        ["Review feedback status (up to 12 results)"]
        + [
            f"{_label(name)} | {_label(cycle)} | {_label(project)} | "
            f"{'pending' if status == 'draft' else status} | deadline {deadline.isoformat()}"
            for _, name, _, cycle, project, status, deadline in reviews
        ]
    )


def pull_requests(request: Request, config: Settings, email: str, lookup: ChatLookup) -> str:
    pool = native_pool(request)
    with pool.connection() as conn:
        repos = conn.execute(
            PROJECTS
            + """
            SELECT DISTINCT p.viewer_id, p.name, r.title, r.id, p.id
            FROM visible_projects p
            JOIN integration.external_links l ON l.project_id=p.id AND l.kind='project_repository'
            JOIN integration.external_records r ON r.id=l.source_id AND r.project_id=p.id
              AND r.kind='repository' AND r.state='active'
            JOIN integration.connections c ON c.id=r.connection_id
              AND c.provider='github' AND c.state='active'
            WHERE %(repo)s::text IS NULL OR lower(r.title)=%(repo)s
            ORDER BY p.name, r.title LIMIT 2
            """,
            {
                **_params(email, lookup),
                "repo": lookup.repository.lower() if lookup.repository else None,
            },
        ).fetchall()
    if not repos:
        return "No linked GitHub repository is visible in your current project scope."
    if len(repos) != 1:
        return (
            "More than one GitHub repository matches. Include the project or owner/repository name."
        )
    user_id, project, repo, repo_id, project_id = repos[0]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repo or ""):
        return "The linked GitHub repository does not have a valid owner and repository name."

    if lookup.kind == "pull_requests" and not lookup.own:
        with pool.connection() as conn:
            stored = conn.execute(
                """
                SELECT data->>'number', title,
                       CASE WHEN data->>'merged_at' IS NOT NULL THEN 'merged' ELSE state END
                FROM integration.external_records
                WHERE parent_id=%(repo_id)s AND project_id=%(project_id)s AND kind='pr'
                  AND (%(number)s::text IS NULL OR data->>'number'=%(number)s::text)
                  AND (%(search)s::text IS NULL OR strpos(lower(title), %(search)s) > 0)
                  AND (%(status)s='all' OR (CASE WHEN data->>'merged_at' IS NOT NULL
                        THEN 'merged' ELSE state END)=%(status)s)
                ORDER BY provider_updated_at DESC NULLS LAST, id LIMIT %(limit)s
                """,
                {**_params(email, lookup), "repo_id": repo_id, "project_id": project_id},
            ).fetchall()
        if stored:
            return "\n".join(
                [f"Synced pull requests for {repo} (up to {LIMIT} results):"]
                + [
                    f"#{number or '?'} {_label(title or '')} | {state}"
                    for number, title, state in stored
                ]
            )

    from .relational_github_user import _token

    try:
        token = _token(pool, user_id, config)
        with httpx.Client(
            base_url="https://api.github.com",
            timeout=4,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        ) as github:
            path = f"/repos/{repo}/pulls"
            if lookup.number:
                path += f"/{lookup.number}"
            if lookup.kind == "pull_request_reviews":
                result = github.get(path + "/reviews", params={"per_page": LIMIT})
                result.raise_for_status()
                reviews = [
                    f"{_label((item.get('user') or {}).get('login') or 'Unknown reviewer')}"
                    f" | {item.get('state')} | {item.get('submitted_at') or 'no submission date'}"
                    for item in result.json()
                ]
                return "\n".join(
                    [f"{repo} PR #{lookup.number} review decisions (up to {LIMIT}):"]
                    + (reviews or ["No review decisions were returned by GitHub."])
                )
            results = github.get(
                path,
                params={
                    "state": lookup.status if lookup.status in {"open", "closed"} else "all",
                    "per_page": 30,
                    "sort": "updated",
                    "direction": "desc",
                },
            )
            results.raise_for_status()
            values = results.json()
            records = [values] if lookup.number else values
            login = None
            if lookup.own:
                identity = github.get("/user")
                identity.raise_for_status()
                login = identity.json()["login"]
    except HTTPException:
        return "Connect or renew your personal GitHub authorization in AcuityFlow to view pull requests."
    except (httpx.HTTPError, ValueError, KeyError):
        return "GitHub couldn’t provide the requested PR data with your current authorization."

    lines = [
        f"Pull requests from {repo} in {_label(project)} (up to {LIMIT} matches in the latest page)."
    ]
    for item in records:
        state = "merged" if item.get("merged_at") else item.get("state")
        if lookup.status not in {"all", state} and not (
            lookup.status == "closed" and state == "merged"
        ):
            continue
        author = (item.get("user") or {}).get("login") or "Unknown author"
        if login and author.casefold() != login.casefold():
            continue
        title = item.get("title") or ""
        if lookup.search and lookup.search.casefold() not in title.casefold():
            continue
        lines.append(f"#{item['number']} {_label(title)} | {state} | {_label(author)}")
        if len(lines) > LIMIT:
            break
    return "\n".join(
        lines if len(lines) > 1 else lines + ["No matches were found in that result set."]
    )
