"""One current GitHub object per provider identity, shared by authorized users."""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import Settings
from .github_user_service import accessible_repositories
from .job_queue import ClaimedJob, PermanentJobError, RetryableJobError, enqueue_job
from .relational_github_poll import _check_response, _download
from .relational_github_user import _token
from .relational_identity import NativeActor
from .relational_identity_routes import native_actor, native_pool

TASK = "canonical_github_sync"
DATA_TYPES = ("issues", "pulls", "comments", "review_comments", "reviews")
REPO_NAME = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
ISSUE_URL = re.compile(r"^https://api\.github\.com/repos/[^/]+/[^/]+/issues/([1-9][0-9]*)$")
PULL_URL = re.compile(r"^https://api\.github\.com/repos/[^/]+/[^/]+/pulls/([1-9][0-9]*)$")
OVERLAP = timedelta(minutes=5)
ACTOR_DEP = Depends(native_actor)
POOL_DEP = Depends(native_pool)
logger = logging.getLogger(__name__)


def queue_login_sync(pool: ConnectionPool, user_id: UUID) -> None:
    """A GitHub outage or queue failure must never turn a valid login into an error."""
    try:
        with pool.connection() as conn:
            queue_sync(conn, user_id)
    except Exception:
        logger.exception("Could not queue GitHub sync after login for user %s", user_id)


def queue_after_write(pool: ConnectionPool, user_id: UUID, repository_id: int,
                      data_type: str, number: int | None = None) -> None:
    """Reconcile a successful direct GitHub write without failing its response."""
    try:
        with pool.connection() as conn:
            queue_sync(conn, user_id, repository_id=repository_id,
                       data_type=data_type, number=number)
    except Exception:
        logger.exception("Could not queue GitHub reconciliation for repository %s", repository_id)


def queue_sync(conn, user_id: UUID, *, repository_id: int | None = None,
               data_type: str = "all", number: int | None = None,
               parent_id: UUID | None = None, project_id: str | None = None,
               project_item_id: str | None = None,
               review_id: int | None = None) -> dict | None:
    """Queue once per active scope; safe to call during login."""
    authorized = conn.execute(
        "SELECT 1 FROM integration.github_users WHERE user_id=%s AND access_token IS NOT NULL",
        (user_id,),
    ).fetchone()
    if not authorized:
        return None
    if data_type != "all" and data_type not in DATA_TYPES and data_type not in {"repository", "projects"}:
        raise ValueError("Unsupported GitHub sync type")
    if repository_id is not None and repository_id <= 0:
        raise ValueError("Invalid GitHub repository")
    if number is not None and number <= 0:
        raise ValueError("Invalid GitHub item")
    if project_id is not None and not re.fullmatch(r"[A-Za-z0-9_=-]{1,256}", project_id):
        raise ValueError("Invalid GitHub project")
    if project_item_id is not None and not re.fullmatch(r"[A-Za-z0-9_=-]{1,256}", project_item_id):
        raise ValueError("Invalid GitHub project item")
    if (project_id or project_item_id) and data_type != "projects":
        raise ValueError("Project scope requires projects data")
    if project_item_id and not project_id:
        raise ValueError("Project item requires its project")
    if review_id is not None and (review_id <= 0 or data_type != "reviews" or not number):
        raise ValueError("Invalid GitHub review")
    # Serialize the active-run check across API replicas. Jobs remain the durable source.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"github:{user_id}:{repository_id}:{data_type}:{number}:{project_id}:{project_item_id}:{review_id}",))
    active = conn.execute(
        """SELECT id, state FROM ops.jobs WHERE kind='scheduled'
           AND payload->>'task'=%s AND payload->>'user_id'=%s
           AND payload->>'repository_id' IS NOT DISTINCT FROM %s
           AND payload->>'data_type'=%s
           AND payload->>'number' IS NOT DISTINCT FROM %s
           AND payload->>'project_id' IS NOT DISTINCT FROM %s
           AND payload->>'project_item_id' IS NOT DISTINCT FROM %s
           AND payload->>'review_id' IS NOT DISTINCT FROM %s
           AND state IN ('pending','running') ORDER BY created_at DESC LIMIT 1""",
        (TASK, str(user_id), str(repository_id) if repository_id else None,
         data_type, str(number) if number else None, project_id, project_item_id,
         str(review_id) if review_id else None),
    ).fetchone()
    if active:
        return {"run_id": active[0], "state": active[1], "queued": False}
    receipt = enqueue_job(
        conn, kind="scheduled", dedupe_key=f"github-sync:{uuid4()}", parent_id=parent_id,
        payload={"task": TASK, "user_id": str(user_id),
                 "repository_id": str(repository_id) if repository_id else None,
                 "data_type": data_type, "number": number,
                 "project_id": project_id, "project_item_id": project_item_id,
                 "review_id": review_id},
    )
    return {"run_id": receipt.id, "state": receipt.state, "queued": True}


def _upsert_repository(conn, repo: dict) -> None:
    conn.execute(
        """INSERT INTO integration.github_repositories
            (github_id,full_name,owner_login,private,has_issues,html_url,synced_at)
           VALUES (%s,%s,%s,coalesce(%s,false),coalesce(%s,true),%s,now())
           ON CONFLICT (github_id) DO UPDATE SET
             full_name=CASE WHEN %s::boolean IS NULL AND %s::boolean IS NULL
                            THEN integration.github_repositories.full_name
                            ELSE excluded.full_name END,
             owner_login=CASE WHEN %s::boolean IS NULL AND %s::boolean IS NULL
                              THEN integration.github_repositories.owner_login
                              ELSE excluded.owner_login END,
             private=CASE WHEN %s::boolean IS NULL THEN integration.github_repositories.private
                          ELSE excluded.private END,
             has_issues=CASE WHEN %s::boolean IS NULL THEN integration.github_repositories.has_issues
                             ELSE excluded.has_issues END,
             html_url=coalesce(excluded.html_url,integration.github_repositories.html_url),
             synced_at=now()""",
        (repo["id"], repo["fullName"], repo["fullName"].split("/", 1)[0],
         repo["private"], repo["hasIssues"], repo["url"],
         repo["private"], repo["hasIssues"],
         repo["private"], repo["hasIssues"],
         repo["private"], repo["hasIssues"]),
    )


def _discover(pool, user_id: UUID, token: str) -> list[dict]:
    repos = accessible_repositories(token)
    ids = [repo["id"] for repo in repos]
    with pool.connection() as conn:
        for repo in repos:
            _upsert_repository(conn, repo)
            conn.execute(
                """INSERT INTO integration.github_repository_access
                    (user_id,repository_id,installation_id,active,verified_at)
                   VALUES (%s,%s,%s,true,now())
                   ON CONFLICT (user_id,repository_id) DO UPDATE SET
                     installation_id=excluded.installation_id,active=true,verified_at=now()""",
                (user_id, repo["id"], repo["installationId"]),
            )
        # Do this only after the complete installation listing succeeded.
        conn.execute(
            """UPDATE integration.github_repository_access SET active=false,verified_at=now()
               WHERE user_id=%s AND NOT (repository_id=ANY(%s::bigint[]))""",
            (user_id, ids),
        )
    return repos


def _scope(conn, repository_id: int, data_type: str):
    return conn.execute(
        """INSERT INTO integration.github_sync_state (scope_kind,scope_key,data_type)
           VALUES ('repository',%s,%s)
           ON CONFLICT (scope_kind,scope_key,data_type) DO UPDATE
             SET scope_key=excluded.scope_key
           RETURNING id,cursor_at""",
        (str(repository_id), data_type),
    ).fetchone()


def _parse_time(value):
    if not value:
        return None
    return datetime.fromisoformat(value)


def _upsert_item(conn, repository_id: int, item: dict, kind: str):
    number, item_id = item.get("number"), item.get("id")
    if type(number) is not int or number <= 0 or type(item_id) is not int or item_id <= 0:
        raise PermanentJobError("GITHUB_ITEM_INVALID")
    is_pull = kind == "pulls" or bool(item.get("pull_request"))
    updated = _parse_time(item.get("updated_at"))
    conn.execute(
        """INSERT INTO integration.github_items
           (repository_id,number,kind,github_issue_id,github_pull_id,title,body,state,
            author_github_id,provider_updated_at,created_at,data)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (repository_id,number) DO UPDATE SET
             kind=CASE WHEN integration.github_items.kind='pull_request'
                        OR excluded.kind='pull_request' THEN 'pull_request' ELSE 'issue' END,
             github_issue_id=coalesce(excluded.github_issue_id,integration.github_items.github_issue_id),
             github_pull_id=coalesce(excluded.github_pull_id,integration.github_items.github_pull_id),
             title=CASE WHEN excluded.provider_updated_at >= integration.github_items.provider_updated_at
                        OR integration.github_items.provider_updated_at IS NULL
                        THEN excluded.title ELSE integration.github_items.title END,
             body=CASE WHEN excluded.provider_updated_at >= integration.github_items.provider_updated_at
                       OR integration.github_items.provider_updated_at IS NULL
                       THEN excluded.body ELSE integration.github_items.body END,
             state=CASE WHEN excluded.provider_updated_at >= integration.github_items.provider_updated_at
                        OR integration.github_items.provider_updated_at IS NULL
                        THEN excluded.state ELSE integration.github_items.state END,
             author_github_id=coalesce(excluded.author_github_id,
                                       integration.github_items.author_github_id),
             provider_updated_at=greatest(excluded.provider_updated_at,
                                         integration.github_items.provider_updated_at),
             data=CASE WHEN excluded.provider_updated_at >= integration.github_items.provider_updated_at
                        OR integration.github_items.provider_updated_at IS NULL
                       THEN integration.github_items.data || excluded.data
                       ELSE integration.github_items.data END,
             synced_at=now(),deleted_at=NULL""",
        (repository_id, number, "pull_request" if is_pull else "issue",
         item_id if kind == "issues" else None, item_id if kind == "pulls" else None,
         item.get("title") or f"#{number}", item.get("body"), item.get("state") or "open",
         (item.get("user") or {}).get("id"), updated,
         _parse_time(item.get("created_at")),
         Jsonb({key: value for key, value in item.items()
                if key not in {"id", "number", "title", "body", "state"}})),
    )
    canonical_id = conn.execute(
        "SELECT id FROM integration.github_items WHERE repository_id=%s AND number=%s",
        (repository_id, number),
    ).fetchone()[0]
    conn.execute(
        """UPDATE integration.github_project_items SET item_id=%s
           WHERE item_id IS NULL AND data->>'repositoryId'=%s AND data->>'number'=%s""",
        (canonical_id, str(repository_id), str(number)),
    )
    return canonical_id


def _upsert_comment(conn, repository_id: int, comment: dict, kind: str):
    url_key = "issue_url" if kind == "conversation" else "pull_request_url"
    pattern = ISSUE_URL if kind == "conversation" else PULL_URL
    match = pattern.fullmatch(comment.get(url_key) or "")
    if not match or type(comment.get("id")) is not int:
        raise PermanentJobError("GITHUB_COMMENT_INVALID")
    repository_name = conn.execute(
        "SELECT full_name FROM integration.github_repositories WHERE github_id=%s",
        (repository_id,),
    ).fetchone()
    expected = f"https://api.github.com/repos/{repository_name[0]}/" if repository_name else ""
    if not expected or not comment[url_key].casefold().startswith(expected.casefold()):
        raise PermanentJobError("GITHUB_COMMENT_SCOPE_CHANGED")
    number = int(match.group(1))
    parent = conn.execute(
        "SELECT id FROM integration.github_items WHERE repository_id=%s AND number=%s",
        (repository_id, number),
    ).fetchone()
    if not parent:
        return False  # The next reconciliation will fetch a parent not yet in this cache.
    conn.execute(
        """INSERT INTO integration.github_comments
           (item_id,github_id,kind,review_github_id,author_github_id,author_login,body,
            created_at,provider_updated_at,data)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (kind,github_id) DO UPDATE SET
             item_id=excluded.item_id,
             review_github_id=coalesce(excluded.review_github_id,
                                       integration.github_comments.review_github_id),
             author_github_id=coalesce(excluded.author_github_id,
                                       integration.github_comments.author_github_id),
             author_login=coalesce(excluded.author_login,
                                   integration.github_comments.author_login),
             body=excluded.body,provider_updated_at=excluded.provider_updated_at,
             data=excluded.data,synced_at=now(),deleted_at=NULL
           WHERE integration.github_comments.provider_updated_at IS NULL OR
                 excluded.provider_updated_at >= integration.github_comments.provider_updated_at""",
        (parent[0], comment["id"], kind, comment.get("pull_request_review_id"),
         (comment.get("user") or {}).get("id"), (comment.get("user") or {}).get("login"),
         comment.get("body") or "", _parse_time(comment.get("created_at")),
         _parse_time(comment.get("updated_at")),
         Jsonb({key: value for key, value in comment.items()
                if key not in {"id", "body"}})),
    )
    return True


def _store_comment(conn, client, repository_id: int, full_name: str,
                   comment: dict, kind: str) -> None:
    if _upsert_comment(conn, repository_id, comment, kind):
        return
    url = comment["issue_url" if kind == "conversation" else "pull_request_url"]
    pattern = ISSUE_URL if kind == "conversation" else PULL_URL
    match = pattern.fullmatch(url)
    if match is None:
        raise PermanentJobError("GITHUB_COMMENT_INVALID")
    parent_kind = "issues" if kind == "conversation" else "pulls"
    raw, _ = _download(client, f"/repos/{full_name}/{parent_kind}/{match.group(1)}")
    try:
        parent = json.loads(raw)
    except ValueError as exc:
        raise PermanentJobError("GITHUB_ITEM_INVALID") from exc
    _upsert_item(conn, repository_id, parent, parent_kind)
    if not _upsert_comment(conn, repository_id, comment, kind):
        raise PermanentJobError("GITHUB_COMMENT_PARENT_MISSING")


def _upsert_review(conn, item_id, review: dict) -> None:
    if type(review.get("id")) is not int or review["id"] <= 0:
        raise PermanentJobError("GITHUB_REVIEW_INVALID")
    conn.execute(
        """INSERT INTO integration.github_reviews
           (github_id,item_id,reviewer_github_id,reviewer_login,state,body,
            submitted_at,provider_updated_at,data)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (github_id) DO UPDATE SET
             item_id=excluded.item_id,state=excluded.state,body=excluded.body,
             reviewer_github_id=excluded.reviewer_github_id,
             reviewer_login=excluded.reviewer_login,
             provider_updated_at=excluded.provider_updated_at,
             data=excluded.data,synced_at=now(),deleted_at=NULL""",
        (review["id"], item_id, (review.get("user") or {}).get("id"),
         (review.get("user") or {}).get("login"), review.get("state") or "PENDING",
         review.get("body"), _parse_time(review.get("submitted_at")),
         _parse_time(review.get("submitted_at")),
         Jsonb({key: value for key, value in review.items()
                if key not in {"id", "body", "state"}})),
    )


def _sync_pull_reviews(pool, client, repository_id: int, full_name: str,
                       pull: dict, review_id: int | None = None) -> set[int]:
    found: set[int] = set()
    for review_page in range(1, 1001):
        reviews, more = _page(
            client, f"/repos/{full_name}/pulls/{pull['number']}/reviews",
            {"per_page": 100, "page": review_page},
        )
        with pool.connection() as conn:
            item_id = _upsert_item(conn, repository_id, pull, "pulls")
            for review in reviews:
                if review_id is None or review.get("id") == review_id:
                    _upsert_review(conn, item_id, review)
                    found.add(review["id"])
        if not more or (review_id is not None and found):
            return found
    raise PermanentJobError("GITHUB_REVIEWS_PAGE_LIMIT")


def _client(token):
    return httpx.Client(
        base_url="https://api.github.com", timeout=25,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "AcuityFlow-Backend"},
    )


def _page(client, path, params):
    raw, more = _download(client, path, params)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise PermanentJobError("GITHUB_PAGE_INVALID") from exc
    if not isinstance(data, list) or len(data) > 100:
        raise PermanentJobError("GITHUB_PAGE_INVALID")
    return data, more


def _graphql(client, query: str, variables: dict) -> dict:
    try:
        response = client.post("https://api.github.com/graphql",
                               json={"query": query, "variables": variables})
    except httpx.RequestError as exc:
        raise RetryableJobError() from exc
    _check_response(response)
    try:
        payload = response.json()
    except ValueError as exc:
        raise PermanentJobError("GITHUB_PROJECTS_INVALID") from exc
    if payload.get("errors") or not isinstance(payload.get("data"), dict):
        raise PermanentJobError("GITHUB_PROJECTS_UNAVAILABLE")
    return payload["data"]


PROJECTS_QUERY = """
query($login:String!,$cursor:String) {
  organization(login:$login) {
    projectsV2(first:100,after:$cursor) {
      nodes { id title updatedAt }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""
PROJECT_ACCESS_QUERY = "query($id:ID!){node(id:$id){id}}"
USER_PROJECTS_QUERY = PROJECTS_QUERY.replace("organization(login:$login)", "user(login:$login)")
PROJECT_ITEMS_QUERY = """
query($id:ID!,$cursor:String) {
  node(id:$id) {
    ... on ProjectV2 {
      items(first:100,after:$cursor) {
        nodes {
          id updatedAt
          content {
            __typename
            ... on Issue { number repository { databaseId } }
            ... on PullRequest { number repository { databaseId } }
            ... on DraftIssue { title body }
          }
          fieldValues(first:100) {
            nodes {
              __typename
              ... on ProjectV2ItemFieldTextValue { text field { ... on ProjectV2FieldCommon { name } } }
              ... on ProjectV2ItemFieldNumberValue { number field { ... on ProjectV2FieldCommon { name } } }
              ... on ProjectV2ItemFieldDateValue { date field { ... on ProjectV2FieldCommon { name } } }
              ... on ProjectV2ItemFieldSingleSelectValue { name field { ... on ProjectV2FieldCommon { name } } }
            }
          }
        }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""


def _sync_projects(pool, user_id: UUID, token: str, *, target_project: str | None = None,
                   target_item: str | None = None) -> None:
    with pool.connection() as conn:
        login = conn.execute("SELECT login FROM integration.github_users WHERE user_id=%s",
                             (user_id,)).fetchone()[0]
        owners = {row[0] for row in conn.execute(
            """SELECT DISTINCT r.owner_login FROM integration.github_repositories r
               JOIN integration.github_repository_access a ON a.repository_id=r.github_id
               WHERE a.user_id=%s AND a.active""", (user_id,)
        )}
    owners.add(login)
    found: set[str] = set()
    item_found = False
    with _client(token) as client:
        for owner in sorted(owners):
            cursor = None
            for _ in range(100):
                query = USER_PROJECTS_QUERY if owner.casefold() == login.casefold() else PROJECTS_QUERY
                data = _graphql(client, query, {"login": owner, "cursor": cursor})
                connection = (data.get("user") or data.get("organization") or {}).get("projectsV2")
                if not isinstance(connection, dict):
                    break
                for project in connection.get("nodes") or []:
                    if not project or not project.get("id"):
                        continue
                    project_id = project["id"]
                    found.add(project_id)
                    if target_project and project_id != target_project:
                        continue
                    with pool.connection() as conn:
                        conn.execute(
                            """INSERT INTO integration.github_projects
                               (node_id,owner_login,title,provider_updated_at,data)
                               VALUES (%s,%s,%s,%s,%s)
                               ON CONFLICT (node_id) DO UPDATE SET
                                 title=excluded.title,provider_updated_at=excluded.provider_updated_at,
                                 synced_at=now(),data=excluded.data""",
                            (project_id, owner, project.get("title") or "Untitled project",
                             _parse_time(project.get("updatedAt")),
                             Jsonb({key: value for key, value in project.items()
                                    if key not in {"id", "title"}})),
                        )
                        conn.execute(
                            """INSERT INTO integration.github_project_access
                               (user_id,project_node_id,active,verified_at)
                               VALUES (%s,%s,true,now())
                               ON CONFLICT (user_id,project_node_id) DO UPDATE
                                 SET active=true,verified_at=now()""",
                            (user_id, project_id),
                        )
                    item_cursor = None
                    seen_project_items: set[str] = set()
                    for _ in range(1000):
                        result = _graphql(client, PROJECT_ITEMS_QUERY,
                                          {"id": project_id, "cursor": item_cursor})
                        items = (result.get("node") or {}).get("items")
                        if not isinstance(items, dict):
                            raise PermanentJobError("GITHUB_PROJECTS_INVALID")
                        with pool.connection() as conn:
                            for entry in items.get("nodes") or []:
                                if not entry or not entry.get("id"):
                                    continue
                                if target_item and entry["id"] != target_item:
                                    continue
                                item_found = True
                                seen_project_items.add(entry["id"])
                                content = entry.get("content") or {}
                                repo_id = (content.get("repository") or {}).get("databaseId")
                                number = content.get("number")
                                linked = None
                                if repo_id and number:
                                    linked = conn.execute(
                                        """SELECT id FROM integration.github_items
                                           WHERE repository_id=%s AND number=%s""",
                                        (repo_id, number),
                                    ).fetchone()
                                # Project fields and draft content are stored here; linked
                                # issues/PRs keep their canonical content in github_items.
                                item_data = {"fieldValues": entry.get("fieldValues"),
                                             "contentType": content.get("__typename"),
                                             "repositoryId": repo_id, "number": number}
                                if content.get("__typename") == "DraftIssue":
                                    item_data["draftBody"] = content.get("body")
                                conn.execute(
                                    """INSERT INTO integration.github_project_items
                                       (node_id,project_node_id,item_id,title,provider_updated_at,data)
                                       VALUES (%s,%s,%s,%s,%s,%s)
                                       ON CONFLICT (node_id) DO UPDATE SET
                                         item_id=excluded.item_id,title=excluded.title,
                                         provider_updated_at=excluded.provider_updated_at,
                                         synced_at=now(),data=excluded.data,deleted_at=NULL""",
                                    (entry["id"], project_id, linked[0] if linked else None,
                                     content.get("title") if content.get("__typename") == "DraftIssue" else None,
                                     _parse_time(entry.get("updatedAt")), Jsonb(item_data)),
                                )
                        page_info = items.get("pageInfo") or {}
                        if not page_info.get("hasNextPage"):
                            break
                        item_cursor = page_info.get("endCursor")
                        if not item_cursor:
                            raise PermanentJobError("GITHUB_PROJECTS_INVALID")
                    else:
                        raise PermanentJobError("GITHUB_PROJECTS_PAGE_LIMIT")
                    if target_item is None:
                        with pool.connection() as conn:
                            conn.execute(
                                """UPDATE integration.github_project_items SET deleted_at=now()
                                   WHERE project_node_id=%s AND deleted_at IS NULL
                                     AND NOT (node_id=ANY(%s::text[]))""",
                                (project_id, list(seen_project_items)),
                            )
                page_info = connection.get("pageInfo") or {}
                if not page_info.get("hasNextPage"):
                    break
                cursor = page_info.get("endCursor")
                if not cursor:
                    raise PermanentJobError("GITHUB_PROJECTS_INVALID")
            else:
                raise PermanentJobError("GITHUB_PROJECTS_PAGE_LIMIT")
    if target_project and target_project not in found:
        raise PermanentJobError("GITHUB_PROJECT_UNAVAILABLE")
    if target_item and not item_found:
        raise PermanentJobError("GITHUB_PROJECT_ITEM_UNAVAILABLE")
    with pool.connection() as conn:
        conn.execute(
            """UPDATE integration.github_project_access SET active=false,verified_at=now()
               WHERE user_id=%s AND NOT (project_node_id=ANY(%s::text[]))""",
            (user_id, list(found)),
        )


def _sync_repository(pool, user_id, repository_id, data_type, number, token,
                     review_id=None):
    with pool.connection() as conn:
        row = conn.execute(
            """SELECT r.full_name,s.cursor_at,s.last_full_at FROM integration.github_repositories r
               JOIN integration.github_repository_access a ON a.repository_id=r.github_id
                 AND a.user_id=%s AND a.active
               LEFT JOIN integration.github_sync_state s ON s.scope_kind='repository'
                 AND s.scope_key=r.github_id::text AND s.data_type=%s
               WHERE r.github_id=%s""",
            (user_id, data_type, repository_id),
        ).fetchone()
    if not row or not REPO_NAME.fullmatch(row[0]):
        raise PermanentJobError("GITHUB_REPOSITORY_UNAVAILABLE")
    full_name, cursor, last_full = row
    if data_type == "repository":
        return
    started = datetime.now(UTC)
    full_scan = not last_full or last_full <= started - timedelta(days=7)
    seen: set[int] = set()
    since = (cursor - OVERLAP).isoformat().replace("+00:00", "Z") if cursor and not full_scan else None
    if number:
        if data_type not in {"issues", "pulls", "comments", "review_comments", "reviews"}:
            raise PermanentJobError("GITHUB_ITEM_SCOPE_INVALID")
        path = f"/repos/{full_name}/" + {
            "issues": f"issues/{number}", "pulls": f"pulls/{number}",
            "comments": f"issues/comments/{number}",
            "review_comments": f"pulls/comments/{number}",
            "reviews": f"pulls/{number}",
        }[data_type]
    else:
        path = f"/repos/{full_name}/" + {
            "issues": "issues", "pulls": "pulls", "comments": "issues/comments",
            "review_comments": "pulls/comments", "reviews": "pulls",
        }[data_type]
    with _client(token) as client:
        repo_raw, _ = _download(client, f"/repos/{full_name}")
        if json.loads(repo_raw).get("id") != repository_id:
            raise PermanentJobError("GITHUB_REPOSITORY_CHANGED")
        if number:
            raw, _ = _download(client, path)
            if data_type == "reviews":
                pull = json.loads(raw)
                if (not _sync_pull_reviews(pool, client, repository_id, full_name,
                                           pull, review_id) and review_id is not None):
                    raise PermanentJobError("GITHUB_REVIEW_UNAVAILABLE")
                return
            with pool.connection() as conn:
                record = json.loads(raw)
                if data_type in {"issues", "pulls"}:
                    _upsert_item(conn, repository_id, record, data_type)
                else:
                    kind = "conversation" if data_type == "comments" else "review"
                    _store_comment(conn, client, repository_id, full_name, record, kind)
            return
        page = 1
        while page <= 10000:
            params = {"state": "all", "per_page": 100, "page": page}
            if data_type in {"issues", "comments", "review_comments"}:
                params.pop("state") if data_type != "issues" else None
                if since:
                    params["since"] = since
            if data_type in {"pulls", "reviews"}:
                params["sort"] = "updated"
                params["direction"] = "desc"
            if data_type == "reviews":
                # Reviews are fetched per PR below; list PRs as the source of PR IDs.
                pass
            records, more = _page(client, path, params)
            with pool.connection() as conn:
                if data_type in {"issues", "pulls"}:
                    for record in records:
                        _upsert_item(conn, repository_id, record, data_type)
                        seen.add(record["number"])
                elif data_type in {"comments", "review_comments"}:
                    for record in records:
                        _store_comment(conn, client, repository_id, full_name, record,
                                       "conversation" if data_type == "comments" else "review")
                        seen.add(record["id"])
            if data_type == "reviews":
                for pull in records:
                    pull_number = pull.get("number")
                    if type(pull_number) is not int:
                        continue
                    seen.update(_sync_pull_reviews(pool, client, repository_id, full_name, pull))
            if not more or (data_type in {"pulls", "reviews"} and cursor and not full_scan and records and
                            all((_parse_time(record.get("updated_at")) or started) < cursor - OVERLAP
                                for record in records)):
                with pool.connection() as conn:
                    if full_scan:
                        if data_type in {"issues", "pulls"}:
                            conn.execute(
                                """UPDATE integration.github_items SET deleted_at=now()
                                   WHERE repository_id=%s AND kind=%s AND deleted_at IS NULL
                                     AND NOT (number=ANY(%s::bigint[]))""",
                                (repository_id,
                                 "issue" if data_type == "issues" else "pull_request",
                                 list(seen)),
                            )
                        elif data_type in {"comments", "review_comments"}:
                            conn.execute(
                                """UPDATE integration.github_comments c SET deleted_at=now()
                                   FROM integration.github_items i
                                   WHERE c.item_id=i.id AND i.repository_id=%s
                                     AND c.kind=%s AND c.deleted_at IS NULL
                                     AND NOT (c.github_id=ANY(%s::bigint[]))""",
                                (repository_id,
                                 "conversation" if data_type == "comments" else "review",
                                 list(seen)),
                            )
                        else:
                            conn.execute(
                                """UPDATE integration.github_reviews v SET deleted_at=now()
                                   FROM integration.github_items i
                                   WHERE v.item_id=i.id AND i.repository_id=%s
                                     AND v.deleted_at IS NULL
                                     AND NOT (v.github_id=ANY(%s::bigint[]))""",
                                (repository_id, list(seen)),
                            )
                    state_id, _ = _scope(conn, repository_id, data_type)
                    conn.execute(
                        """UPDATE integration.github_sync_state SET
                           cursor_at=greatest(cursor_at,%s),
                           last_full_at=CASE WHEN %s THEN now() ELSE last_full_at END,
                           last_success_at=now(),last_error=NULL
                           WHERE id=%s""",
                        (started, full_scan, state_id),
                    )
                return
            page += 1
    raise PermanentJobError("GITHUB_PAGE_LIMIT")


def run_sync(pool: ConnectionPool, settings: Settings, job: ClaimedJob) -> None:
    payload = job.payload
    try:
        user_id = UUID(payload["user_id"])
        repository_id = int(payload["repository_id"]) if payload.get("repository_id") else None
        data_type = payload.get("data_type", "all")
        number = int(payload["number"]) if payload.get("number") else None
    except (KeyError, TypeError, ValueError) as exc:
        raise PermanentJobError("GITHUB_SYNC_JOB_INVALID") from exc
    if data_type not in (*DATA_TYPES, "repository", "projects", "all"):
        raise PermanentJobError("GITHUB_SYNC_JOB_INVALID")
    try:
        token = _token(pool, user_id, settings)
        if data_type == "projects" and repository_id is None:
            _sync_projects(pool, user_id, token,
                           target_project=payload.get("project_id"),
                           target_item=payload.get("project_item_id"))
            return
        if repository_id is None:
            repositories = _discover(pool, user_id, token)
            with pool.connection() as conn:
                for repo in repositories:
                    for kind in DATA_TYPES:
                        queue_sync(conn, user_id, repository_id=repo["id"],
                                   data_type=kind, parent_id=job.id)
                queue_sync(conn, user_id, data_type="projects", parent_id=job.id)
            return
        # A targeted request still verifies current access at GitHub before using a cache.
        if data_type in {"all", "repository"}:
            repositories = _discover(pool, user_id, token)
            if repository_id not in {repo["id"] for repo in repositories}:
                raise PermanentJobError("GITHUB_REPOSITORY_UNAVAILABLE")
            if data_type == "repository":
                return
        else:
            with pool.connection() as conn:
                known = conn.execute(
                    """SELECT 1 FROM integration.github_repository_access
                       WHERE user_id=%s AND repository_id=%s AND active""",
                    (user_id, repository_id),
                ).fetchone()
            if not known and repository_id not in {
                repo["id"] for repo in _discover(pool, user_id, token)
            }:
                raise PermanentJobError("GITHUB_REPOSITORY_UNAVAILABLE")
        if data_type == "all":
            with pool.connection() as conn:
                for kind in DATA_TYPES:
                    queue_sync(conn, user_id, repository_id=repository_id,
                               data_type=kind, parent_id=job.id)
            return
        _sync_repository(pool, user_id, repository_id, data_type, number, token,
                         payload.get("review_id"))
    except HTTPException as exc:
        if exc.status_code in {401, 403}:
            raise PermanentJobError("GITHUB_AUTHORIZATION_UNAVAILABLE") from exc
        raise RetryableJobError() from exc


def router(settings: Settings | None = None) -> APIRouter:
    settings = settings or Settings()
    result = APIRouter(prefix="/api/v2/github", tags=["Canonical GitHub sync"])

    def verified_project_ids(pool: ConnectionPool, user_id: UUID,
                             project_ids: list[str]) -> set[str]:
        token = _token(pool, user_id, settings)
        verified = set()
        try:
            with _client(token) as client:
                for project_id in project_ids:
                    data = _graphql(client, PROJECT_ACCESS_QUERY, {"id": project_id})
                    if (data.get("node") or {}).get("id") == project_id:
                        verified.add(project_id)
        except (PermanentJobError, RetryableJobError) as exc:
            raise HTTPException(503, "GitHub project access cannot be verified") from exc
        return verified

    @result.post("/sync", status_code=202)
    def sync_all(actor: NativeActor = ACTOR_DEP, pool: ConnectionPool = POOL_DEP):
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id) or {"state": "disconnected"}

    @result.post("/repositories/{repository_id}/sync", status_code=202)
    def sync_repository(repository_id: int, data_type: str = Query("all"),
                        actor: NativeActor = ACTOR_DEP,
                        pool: ConnectionPool = POOL_DEP):
        if data_type not in (*DATA_TYPES, "repository", "all"):
            raise HTTPException(422, "Invalid GitHub sync type")
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id, repository_id=repository_id,
                              data_type=data_type)

    @result.post("/projects/sync", status_code=202)
    def sync_projects(actor: NativeActor = ACTOR_DEP, pool: ConnectionPool = POOL_DEP):
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id, data_type="projects")

    @result.get("/projects")
    def list_projects(actor: NativeActor = ACTOR_DEP,
                      pool: ConnectionPool = POOL_DEP):
        with pool.connection() as conn:
            projects = conn.execute(
                """SELECT p.node_id,p.title,p.owner_login,p.synced_at
                   FROM integration.github_projects p
                   JOIN integration.github_project_access a
                     ON a.project_node_id=p.node_id
                   WHERE a.user_id=%s AND a.active
                   ORDER BY p.title,p.node_id""", (actor.user_id,)
            ).fetchall()
        visible = verified_project_ids(pool, actor.user_id,
                                       [record[0] for record in projects])
        return [{"id": node_id, "title": title, "owner": owner,
                 "synced_at": synced_at} for node_id, title, owner, synced_at in projects
                if node_id in visible]

    @result.get("/projects/{project_id}/items")
    def list_project_items(project_id: str, page: int = Query(1, ge=1, le=1000),
                           actor: NativeActor = ACTOR_DEP,
                           pool: ConnectionPool = POOL_DEP):
        with pool.connection() as conn:
            access = conn.execute(
                """SELECT 1 FROM integration.github_project_access
                   WHERE user_id=%s AND project_node_id=%s AND active""",
                (actor.user_id, project_id),
            ).fetchone()
            if not access:
                raise HTTPException(404, "GitHub project not available")
        if project_id not in verified_project_ids(pool, actor.user_id, [project_id]):
            raise HTTPException(404, "GitHub project not available")
        with pool.connection() as conn:
            records = conn.execute(
                """SELECT pi.node_id,coalesce(i.title,pi.title,'Untitled item'),
                          pi.data->>'contentType',pi.synced_at
                   FROM integration.github_project_items pi
                   LEFT JOIN integration.github_items i ON i.id=pi.item_id
                   WHERE pi.project_node_id=%s AND pi.deleted_at IS NULL
                   ORDER BY pi.node_id LIMIT 100 OFFSET %s""",
                (project_id, (page - 1) * 100),
            ).fetchall()
            return [{"id": node_id, "title": title, "kind": kind,
                     "synced_at": synced_at} for node_id, title, kind, synced_at in records]

    @result.post("/projects/{project_id}/sync", status_code=202)
    def sync_one_project(project_id: str, actor: NativeActor = ACTOR_DEP,
                         pool: ConnectionPool = POOL_DEP):
        if not re.fullmatch(r"[A-Za-z0-9_=-]{1,256}", project_id):
            raise HTTPException(422, "Invalid GitHub project")
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id, data_type="projects",
                              project_id=project_id)

    @result.post("/projects/{project_id}/items/{item_id}/sync", status_code=202)
    def sync_project_item(project_id: str, item_id: str,
                          actor: NativeActor = ACTOR_DEP,
                          pool: ConnectionPool = POOL_DEP):
        if not all(re.fullmatch(r"[A-Za-z0-9_=-]{1,256}", value)
                   for value in (project_id, item_id)):
            raise HTTPException(422, "Invalid GitHub project item")
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id, data_type="projects",
                              project_id=project_id, project_item_id=item_id)

    @result.post("/repositories/{repository_id}/{kind}/{number}/sync", status_code=202)
    def sync_item(repository_id: int, kind: str, number: int,
                  actor: NativeActor = ACTOR_DEP,
                  pool: ConnectionPool = POOL_DEP):
        if kind not in {"issues", "pulls"} or number <= 0:
            raise HTTPException(422, "Invalid GitHub item")
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id, repository_id=repository_id,
                              data_type=kind, number=number)

    @result.post("/repositories/{repository_id}/comments/{kind}/{comment_id}/sync", status_code=202)
    def sync_comment(repository_id: int, kind: str, comment_id: int,
                     actor: NativeActor = ACTOR_DEP, pool: ConnectionPool = POOL_DEP):
        if kind not in {"comments", "review_comments"} or comment_id <= 0:
            raise HTTPException(422, "Invalid GitHub comment")
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id, repository_id=repository_id,
                              data_type=kind, number=comment_id)

    @result.post("/repositories/{repository_id}/pulls/{number}/reviews/{review_id}/sync",
                 status_code=202)
    def sync_review(repository_id: int, number: int, review_id: int,
                    actor: NativeActor = ACTOR_DEP,
                    pool: ConnectionPool = POOL_DEP):
        if number <= 0 or review_id <= 0:
            raise HTTPException(422, "Invalid GitHub review")
        with pool.connection() as conn:
            return queue_sync(conn, actor.user_id, repository_id=repository_id,
                              data_type="reviews", number=number, review_id=review_id)

    @result.get("/sync/{run_id}")
    def status(run_id: UUID, actor: NativeActor = ACTOR_DEP,
               pool: ConnectionPool = POOL_DEP):
        with pool.connection() as conn:
            row = conn.execute(
                """WITH RECURSIVE related AS (
                     SELECT id,state,last_error,created_at,completed_at
                     FROM ops.jobs WHERE id=%s AND payload->>'task'=%s
                       AND payload->>'user_id'=%s
                     UNION ALL
                     SELECT j.id,j.state,j.last_error,j.created_at,j.completed_at
                     FROM ops.jobs j JOIN related p ON j.parent_id=p.id
                     WHERE j.payload->>'task'=%s AND j.payload->>'user_id'=%s
                   )
                   SELECT count(*),
                     CASE WHEN bool_or(state='dead') THEN 'dead'
                          WHEN bool_or(state IN ('pending','running')) THEN 'running'
                          ELSE 'succeeded' END,
                     max(last_error) FILTER (WHERE state='dead'),
                     min(created_at),max(completed_at),
                     count(*) FILTER (WHERE state='succeeded')
                   FROM related HAVING count(*) > 0""",
                (run_id, TASK, str(actor.user_id), TASK, str(actor.user_id)),
            ).fetchone()
        if not row:
            raise HTTPException(404, "GitHub sync run not found")
        return {"run_id": run_id, "state": row[1], "error": row[2],
                "started_at": row[3], "completed_at": row[4],
                "completed_jobs": row[5], "total_jobs": row[0]}

    return result
