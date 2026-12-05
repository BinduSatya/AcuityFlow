"""Delegated GitHub App access for the signed-in AcuityFlow user."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from .services import find

ROOT = "https://api.github.com"


def _cipher(key: str) -> Fernet:
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "GITHUB_TOKEN_ENCRYPTION_KEY must be a Fernet key") from exc


def validate_encryption_key(key: str) -> None:
    _cipher(key)


def save_credentials(store, user_id: str, credentials: dict, key: str) -> None:
    if not all(
        credentials.get(field)
        for field in ("access_token", "refresh_token", "expires_in", "refresh_token_expires_in")
    ):
        raise HTTPException(502, "GitHub did not return renewable user authorization")
    stamp = datetime.now(UTC)
    expires_in = credentials.get("expires_in")
    refresh_in = credentials.get("refresh_token_expires_in")
    encrypted = _cipher(key)
    with store.transaction() as tables:
        user = find(tables["users"], user_id)
        if not user or user.get("github_user_id") != credentials["id"]:
            raise HTTPException(403, "GitHub account is not linked to this user")
        user["github_credentials"] = {
            "access": encrypted.encrypt(credentials["access_token"].encode()).decode(),
            "refresh": encrypted.encrypt(credentials["refresh_token"].encode()).decode()
            if credentials.get("refresh_token")
            else None,
            "access_expires_at": (stamp + timedelta(seconds=int(expires_in))).isoformat()
            if expires_in
            else None,
            "refresh_expires_at": (stamp + timedelta(seconds=int(refresh_in))).isoformat()
            if refresh_in
            else None,
        }


def _decrypt(cipher: Fernet, value: str) -> str:
    try:
        return cipher.decrypt(value.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise HTTPException(503, "GitHub credentials cannot be decrypted") from exc


def user_token(store, actor: dict, key: str, client_id: str, client_secret: str) -> str:
    cipher = _cipher(key)
    user = find(store.snapshot()["tables"]["users"], actor["userId"])
    credentials = user.get("github_credentials") if user else None
    if not user or not user.get("github_user_id") or not credentials:
        raise HTTPException(403, "Link your GitHub account to use repositories")
    expires = credentials.get("access_expires_at")
    if not expires or datetime.fromisoformat(expires) > datetime.now(UTC) + timedelta(minutes=2):
        return _decrypt(cipher, credentials["access"])
    with store.transaction() as tables:
        user = find(tables["users"], actor["userId"])
        credentials = user.get("github_credentials") if user else None
        if not user or not user.get("github_user_id") or not credentials:
            raise HTTPException(403, "Link your GitHub account to use repositories")
        expires = credentials.get("access_expires_at")
        if not expires or datetime.fromisoformat(expires) > datetime.now(UTC) + timedelta(
            minutes=2
        ):
            return _decrypt(cipher, credentials["access"])
        refresh = credentials.get("refresh")
        refresh_expires = credentials.get("refresh_expires_at")
        if not refresh or (
            refresh_expires and datetime.fromisoformat(refresh_expires) <= datetime.now(UTC)
        ):
            raise HTTPException(403, "GitHub authorization expired; reconnect your account")
        try:
            response = httpx.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": _decrypt(cipher, refresh),
                },
                timeout=15,
            )
            response.raise_for_status()
            renewed = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(502, "Could not refresh GitHub authorization") from exc
        if not all(
            renewed.get(field)
            for field in ("access_token", "refresh_token", "expires_in", "refresh_token_expires_in")
        ):
            raise HTTPException(403, "GitHub authorization expired; reconnect your account")
        stamp = datetime.now(UTC)
        credentials.update(
            access=cipher.encrypt(renewed["access_token"].encode()).decode(),
            refresh=cipher.encrypt(renewed["refresh_token"].encode()).decode(),
            access_expires_at=(stamp + timedelta(seconds=int(renewed["expires_in"]))).isoformat(),
            refresh_expires_at=(
                stamp + timedelta(seconds=int(renewed["refresh_token_expires_in"]))
            ).isoformat(),
        )
        return renewed["access_token"]


def github_request(token: str, method: str, path: str, *, body: dict | None = None, params=None):
    try:
        with httpx.Client(
            base_url=ROOT,
            timeout=15,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "AcuityFlow-Backend",
            },
        ) as client:
            response = client.request(method, path, json=body, params=params)
    except httpx.RequestError as exc:
        raise HTTPException(502, "GitHub request failed") from exc
    if response.status_code == 401:
        raise HTTPException(403, "GitHub authorization expired; reconnect your account")
    if response.status_code in {403, 404}:
        raise HTTPException(403, "GitHub denied access to this repository or operation")
    if response.status_code == 422:
        raise HTTPException(422, "GitHub rejected these fields or repository settings")
    if response.status_code == 409:
        raise HTTPException(409, "GitHub rejected the operation due to a conflict")
    if not response.is_success:
        raise HTTPException(502, "GitHub request failed")
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(502, "Invalid GitHub response") from exc


def _pages(token: str, path: str):
    rows = []
    for page in range(1, 101):
        data = github_request(token, "GET", path, params={"per_page": 100, "page": page})
        if not isinstance(data, dict):
            raise HTTPException(502, "Invalid GitHub installation response")
        batch = (
            data.get("installations") if path == "/user/installations" else data.get("repositories")
        )
        if not isinstance(batch, list):
            raise HTTPException(502, "Invalid GitHub installation response")
        rows.extend(batch)
        if len(batch) < 100:
            return rows
    raise HTTPException(422, "Too many GitHub installations or repositories")


def app_install_url(slug: str) -> str | None:
    """Return the GitHub page where a user installs or reconfigures the App."""
    slug = slug.strip()
    if not slug or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", slug):
        return None
    return f"https://github.com/apps/{slug}/installations/new"


def has_installation(token: str) -> bool:
    """Whether the user can reach at least one installation of this GitHub App."""
    data = github_request(token, "GET", "/user/installations", params={"per_page": 1})
    return isinstance(data, dict) and bool(data.get("total_count"))


def accessible_repositories(token: str) -> list[dict]:
    result = {}
    for installation in _pages(token, "/user/installations"):
        installation_id = installation.get("id")
        if not isinstance(installation_id, int):
            continue
        for repo in _pages(token, f"/user/installations/{installation_id}/repositories"):
            if isinstance(repo.get("id"), int) and isinstance(repo.get("full_name"), str):
                result[repo["id"]] = {
                    "id": repo["id"],
                    "fullName": repo["full_name"],
                    "url": repo.get("html_url"),
                    "private": repo.get("private", False),
                    "hasIssues": repo.get("has_issues", True),
                    "installationId": installation_id,
                }
    return list(result.values())


def authorized_repo(token: str, repository_id: int) -> dict:
    repo = next((row for row in accessible_repositories(token) if row["id"] == repository_id), None)
    if not repo:
        raise HTTPException(
            403, "This repository is not available to your GitHub App authorization"
        )
    return repo


def repository_items(token: str, repo: dict, kind: str, *, page: int = 1, page_size: int = 100):
    if kind == "issues" and not repo.get("hasIssues", True):
        return []
    return github_request(
        token,
        "GET",
        f"/repos/{repo['fullName']}/{kind}",
        params={"state": "all", "per_page": page_size, "page": page},
    )


def repository_work(token: str, repository_ids: list[int]) -> list[dict]:
    repos = {repo["id"]: repo for repo in accessible_repositories(token)}
    selected = [repos[repo_id] for repo_id in dict.fromkeys(repository_ids) if repo_id in repos]

    def preview(repo: dict, kind: str) -> dict:
        try:
            items = repository_items(token, repo, kind, page_size=30)
            if not isinstance(items, list):
                raise HTTPException(502, "Invalid GitHub repository response")
            if kind == "issues":
                items = [item for item in items if "pull_request" not in item]
            return {
                "items": [
                    {"number": item["number"], "title": item["title"], "url": item["html_url"]}
                    for item in items[:5]
                ],
                "error": None,
            }
        except HTTPException as exc:
            return {"items": [], "error": str(exc.detail)}
        except (KeyError, TypeError):
            return {"items": [], "error": "Invalid GitHub repository response"}

    with ThreadPoolExecutor(max_workers=4) as executor:
        previews = {
            (repo["id"], kind): executor.submit(preview, repo, kind)
            for repo in selected
            for kind in ("issues", "pulls")
        }
        return [
            {
                "id": repo["id"],
                "name": repo["fullName"],
                "issues": previews[repo["id"], "issues"].result(),
                "pulls": previews[repo["id"], "pulls"].result(),
            }
            for repo in selected
        ]


def personal_work(token: str, kind: str, page: int) -> dict:
    repositories = {
        f"{ROOT}/repos/{repo['fullName']}".casefold(): repo["fullName"]
        for repo in accessible_repositories(token)
    }
    if not repositories:
        return {"items": [], "hasMore": False, "incomplete": False}

    qualifier = "is:issue" if kind == "issues" else "is:pull-request"
    page_size = 100
    result = github_request(
        token,
        "GET",
        "/search/issues",
        params={
            "q": f"{qualifier} (author:@me OR assignee:@me)",
            "advanced_search": "true",
            "sort": "updated",
            "order": "desc",
            "per_page": page_size,
            "page": page,
        },
    )
    if (
        not isinstance(result, dict)
        or not isinstance(result.get("items"), list)
        or not isinstance(result.get("total_count"), int)
    ):
        raise HTTPException(502, "Invalid GitHub search response")

    items = []
    for item in result["items"]:
        repository = repositories.get((item.get("repository_url") or "").casefold())
        if repository:
            pull_request = item.get("pull_request") or {}
            items.append(
                {
                    "id": item["id"],
                    "number": item["number"],
                    "title": item["title"],
                    "url": item["html_url"],
                    "state": "merged" if pull_request.get("merged_at") else item["state"],
                    "repository": repository,
                }
            )
    # Search can include public repositories outside the installation. Use the
    # unfiltered result count for pagination and GitHub's 1,000-result limit.
    return {
        "items": items,
        "hasMore": page * page_size < min(result["total_count"], 1000),
        "incomplete": bool(result.get("incomplete_results")) or result["total_count"] > 1000,
    }


def repository_action(
    token: str,
    repository_id: int,
    method: str,
    kind: str,
    number: int | None = None,
    body: dict | None = None,
    *,
    repo: dict | None = None,
):
    repo = repo or authorized_repo(token, repository_id)
    if kind not in {"issues", "pulls"}:
        raise HTTPException(422, "Unsupported GitHub resource")
    path = f"/repos/{repo['fullName']}/{kind}"
    if number is not None:
        path += f"/{number}"
    return github_request(
        token,
        method,
        path,
        body=body,
        params={"state": "all", "per_page": 100} if method == "GET" else None,
    )
