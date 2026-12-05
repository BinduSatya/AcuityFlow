"""Read the shared GitHub cache after the caller's access is verified."""

from uuid import UUID


def _item(record: tuple) -> dict:
    (data, github_id, number, title, body, state, kind, full_name) = record
    result = dict(data or {})
    result.update(id=github_id, number=number, title=title, body=body,
                  state=state, html_url=f"https://github.com/{full_name}/"
                  f"{'pull' if kind == 'pull_request' else 'issues'}/{number}")
    if kind == "pull_request":
        result["pull_request"] = result.get("pull_request") or {}
    else:
        result.pop("pull_request", None)
    return result


def repository_items(conn, repository_id: int, kind: str, page: int = 1,
                     page_size: int = 100) -> list[dict]:
    records = conn.execute(
        """SELECT i.data,coalesce(i.github_pull_id,i.github_issue_id),i.number,
                  i.title,i.body,i.state,i.kind,r.full_name
           FROM integration.github_items i
           JOIN integration.github_repositories r ON r.github_id=i.repository_id
           WHERE i.repository_id=%s AND i.kind=%s AND i.deleted_at IS NULL
           ORDER BY i.provider_updated_at DESC NULLS LAST,i.number DESC
           LIMIT %s OFFSET %s""",
        (repository_id, "issue" if kind == "issues" else "pull_request",
         page_size, (page - 1) * page_size),
    ).fetchall()
    return [_item(record) for record in records]


def repository_comments(conn, repository_id: int, number: int) -> list[dict]:
    records = conn.execute(
        """SELECT c.github_id,c.body,c.author_login,c.data
           FROM integration.github_comments c
           JOIN integration.github_items i ON i.id=c.item_id
           WHERE i.repository_id=%s AND i.number=%s AND c.kind='conversation'
             AND c.deleted_at IS NULL
           ORDER BY c.created_at,c.github_id""",
        (repository_id, number),
    ).fetchall()
    return [{**(data or {}), "id": github_id, "body": body,
             "user": {"login": author_login}} for github_id, body, author_login, data in records]


def pull_reviews(conn, repository_id: int, number: int) -> list[dict]:
    records = conn.execute(
        """SELECT v.github_id,v.state,v.body,v.reviewer_login
           FROM integration.github_reviews v
           JOIN integration.github_items i ON i.id=v.item_id
           WHERE i.repository_id=%s AND i.number=%s AND i.kind='pull_request'
             AND v.deleted_at IS NULL
           ORDER BY v.submitted_at NULLS LAST,v.github_id""",
        (repository_id, number),
    ).fetchall()
    return [{"id": github_id, "state": state, "body": body,
             "user": {"login": login}} for github_id, state, body, login in records]


def pull_review_comments(conn, repository_id: int, number: int) -> list[dict]:
    records = conn.execute(
        """SELECT c.github_id,c.body,c.author_login
           FROM integration.github_comments c
           JOIN integration.github_items i ON i.id=c.item_id
           WHERE i.repository_id=%s AND i.number=%s AND i.kind='pull_request'
             AND c.kind='review' AND c.deleted_at IS NULL
           ORDER BY c.created_at,c.github_id""",
        (repository_id, number),
    ).fetchall()
    return [{"id": github_id, "body": body, "user": {"login": login}}
            for github_id, body, login in records]


def repository_previews(conn, repositories: list[dict]) -> list[dict]:
    result = []
    for repo in repositories:
        work = {"id": repo["id"], "name": repo["fullName"]}
        for kind in ("issues", "pulls"):
            items = repository_items(conn, repo["id"], kind, page_size=5)
            work[kind] = {"items": [{"number": item["number"], "title": item["title"],
                                      "url": item["html_url"]} for item in items],
                          "error": None}
        result.append(work)
    return result


def personal_work(conn, user_id: UUID, repository_ids: list[int], kind: str,
                  page: int) -> dict:
    if not repository_ids:
        return {"items": [], "hasMore": False, "incomplete": False}
    github_user = conn.execute(
        "SELECT github_id,login FROM integration.github_users WHERE user_id=%s",
        (user_id,),
    ).fetchone()
    if github_user is None:
        return {"items": [], "hasMore": False, "incomplete": False}
    github_id, login = github_user
    records = conn.execute(
        """SELECT i.data,coalesce(i.github_pull_id,i.github_issue_id),i.number,
                  i.title,i.body,i.state,i.kind,r.full_name
           FROM integration.github_items i
           JOIN integration.github_repositories r ON r.github_id=i.repository_id
           WHERE i.repository_id=ANY(%s::bigint[]) AND i.kind=%s
             AND i.deleted_at IS NULL
             AND (i.author_github_id=%s OR EXISTS (
               SELECT FROM jsonb_array_elements(
                 CASE WHEN jsonb_typeof(i.data->'assignees')='array'
                      THEN i.data->'assignees' ELSE '[]'::jsonb END
               ) assignee WHERE assignee->>'login'=%s))
           ORDER BY i.provider_updated_at DESC NULLS LAST,i.repository_id,i.number DESC
           LIMIT 101 OFFSET %s""",
        (repository_ids, "issue" if kind == "issues" else "pull_request",
         github_id, login, (page - 1) * 100),
    ).fetchall()
    items = []
    for record in records[:100]:
        item = _item(record)
        items.append({"id": item["id"], "number": item["number"],
                      "title": item["title"], "url": item["html_url"],
                      "state": "merged" if item.get("merged_at") else item["state"],
                      "repository": record[-1]})
    return {"items": items, "hasMore": len(records) > 100, "incomplete": False}
