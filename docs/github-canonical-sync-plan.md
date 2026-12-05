# Canonical GitHub sync plan

**Status:** Implemented for current GitHub provider objects. Migrations `0023` through `0029` establish canonical identities, retire matched legacy comment bodies and issue fields, compact redundant JSON keys, and track removed reviews and Project items. Login queues incremental jobs; weekly complete scans reconcile deletions. Personal issue, PR, comment, review, and project screens read canonical records. Repository reads verify live GitHub access, and Project reads verify live GraphQL access. Manual refresh is available for repositories, each data type, individual issues, PRs, comments, reviews, Projects and Project items. `work.work_items` remains a distinct native ticket with its own editable workflow state and local projection; `integration.external_records.agreed_data` is the historical conflict baseline, not another current GitHub provider object. Legacy imports that cannot be matched to a canonical GitHub ID remain untouched for safe later reconciliation.

## Goal and invariant

After each successful password or GitHub login, enqueue a durable background sync if the user has an active GitHub authorization. Also provide manual refresh for all data, a repository, each data type, and an individual issue or pull request.

Store **one current GitHub record per GitHub identity**, regardless of how many AcuityFlow users can access it or how many times it is fetched. A GitHub pull request is one item, even though GitHub's issues API also returns it. User access and AcuityFlow project membership are links to that item, not copies of it. Show an item once in a list even when it is accessible through several paths.

This invariant applies to current provider data. Job receipts, audit events and retained backups are historical records, not additional current GitHub items.

## Current structure and required change

| Existing object | Current use | Problem for this goal |
| --- | --- | --- |
| `integration.github_users` | One encrypted, renewable GitHub authorization per AcuityFlow user | Keep it; it is the credential source, not a data cache. |
| `integration.connections` | Repository connection, keyed by `repository:<GitHub ID>` | Connection settings and project mapping are mixed with provider identity. |
| `integration.external_records` | Repository, issue and comment imports; unique on `(connection_id, kind, external_id)` | The same GitHub item can appear under multiple connections. It also stores provider fields and project linkage in one row. |
| `integration.external_links` | Repository-to-project mapping | `repository_owner_uq` limits a repository record to one project. Keep that product rule unless multi-project mapping is explicitly required. |
| `work.work_items` and `work.work_comments` | Native tickets and comments | The current GitHub importer copies issue title/body/status and comment body here. These copies must become references or local overrides. |
| `ops.jobs` | Durable queue with leases, retries and deduplication | Reuse it for login and manual sync. |
| `integration.connections.issues_polled_through` | One issue cursor per project connection | Replace with independent cursors per GitHub repository and data type. |

Relevant code: `backend/app/relational_github.py`, `relational_github_poll.py`, `relational_github_user.py`, `relational_identity_routes.py`, `worker.py`, and `frontend/src/app/NativeGitHubAccount.tsx` / `NativeGitHub.tsx`.

## Target database model

Use an Alembic migration. Names below are proposed; finalize them against the migration graph before implementation.

1. **`integration.github_repositories`**: `github_id bigint PRIMARY KEY`, GraphQL node ID if available, full name, owner, visibility, current metadata, provider update time, last fetched time, and lifecycle state. Repository renames update the row keyed by immutable GitHub ID.
2. **`integration.github_items`**: one row per GitHub issue **or** pull request, with nullable `github_issue_id bigint UNIQUE`, nullable `github_pull_id bigint UNIQUE`, `repository_id` FK, issue/PR number, `kind`, title, body, state, author GitHub ID, provider timestamps, and current JSON fields not yet normalized. Require at least one provider ID and add `UNIQUE (repository_id, number)`. GitHub's issues and pulls APIs can give a PR different numeric object IDs; match them by `(repository_id, number)` and retain both IDs on the **same** `pull_request` row. Keep PR-specific fields on that row.
3. **`integration.github_comments`**: one row per GitHub comment ID and comment type, with `item_id` FK, author, body and timestamps. Distinguish conversation comments from code review comments. Use `(comment_type, github_id)` as the unique key because the APIs have different comment resources. Edited comments update the row; deleted comments are tombstoned.
4. **`integration.github_reviews`**: one row per GitHub PR review ID, linked to a pull request; store state, reviewer, body and submitted/updated times. A review's code comments live in `github_comments` and reference this review when available.
5. **`integration.github_projects` and `integration.github_project_items`**: GitHub Projects v2 node IDs are the unique keys. Project items refer to a canonical issue/PR when one exists; draft items have their own content. Store field values once on the project item. Projects can be user- or organization-owned and are not assumed to belong to one repository.
6. **`integration.github_repository_access`**: `(user_id, repository_id)` primary key, installation ID, observed permission, `last_verified_at`, and active/revoked state. Add equivalent user-to-project access only if Projects permissions do not follow repository access. Cached reads must join these grants and the current AcuityFlow organization/project scope. For immediate revocation guarantees, revalidate GitHub access at read time; otherwise document a bounded access-staleness interval and consume installation/removal webhooks. A successful complete discovery can revoke missing grants; a failed or partial discovery cannot.
7. **`integration.github_sync_state`**: unique scope `(repository_id, data_type)` or `(project_id, data_type)`, last completed high-water timestamp/cursor, last success, last error, and active run ID. The worker advances this only after a complete pass. It is shared across users; jobs record the initiating user and authorization source, not another copy of the data.
8. **Native mapping**: add `work.work_items.github_item_id` as a nullable FK with a unique index for the currently supported one-project-per-repository mapping. For GitHub-backed items, provider title/body come from `github_items`; nullable native title/description become **local overrides only** if the product allows local divergence. Preserve native workflow fields and the existing conflict baseline separately. Link GitHub comments to native items in queries rather than inserting their body into `work.work_comments`. Native-only items and comments continue using their existing columns.

Do not put a list of user IDs inside provider JSON. Use indexed access rows. Do not use `integration.external_records` as the new canonical store: its connection-scoped uniqueness cannot enforce the required global invariant.

## Sync flow

1. **Login trigger.** Once authentication succeeds, check `integration.github_users`. Enqueue `github_user_sync` in `ops.jobs` in a short transaction; do not call GitHub during login. Trigger after password login, GitHub login callback, and initial account linking. Failed or disconnected authorization should not fail login. Coalesce overlapping runs for the same user, and record a requested follow-up pass so every login causes a sync attempt without duplicate concurrent scans.
2. **Discovery.** Refresh the user's accessible App installations and repositories. Upsert canonical repository rows and user access rows. Reconcile lost access only after the complete listing succeeds. Refresh the authorized Projects list in its own permission-aware step.
3. **Scheduling.** Queue bounded child jobs per repository/data type. Use one shared active sync per `(repository, data type)`; if another user logs in during it, reuse that run. Use a token that is currently authorized for the repository. Never persist a token in job payloads.
4. **Fetching.** Upsert each page by immutable GitHub ID in a transaction. Fetch issues, PR details, issue/PR conversation comments, PR reviews and code review comments separately. A repository issue response that represents a PR enriches its canonical PR row. Fetch project items separately using Projects v2 access.
5. **Checkpointing.** Save the stage's high-water mark only after all pages succeed. Use a short overlap around update timestamps and idempotent upserts. Run occasional full reconciliation for deletion, missed webhook and surfaces without a reliable `since` filter. Use conditional requests where supported. Respect pagination, rate-limit reset and retry headers.
6. **Webhooks and writes.** Route signed GitHub events through the same canonical upsert functions. A direct user write returns a provider response that also upserts the canonical item before the UI refreshes. Existing project issue imports must read from or write to the canonical row, never create a second provider record.

## API and UI controls

Add `POST /api/v2/github/sync` for all accessible data, `POST /api/v2/github/repositories/{id}/sync` with a validated data type (`repository`, `issues`, `pulls`, `comments`, `reviews`), a Projects sync endpoint, and item-level refresh endpoints for an issue, PR, comment, review or project item. Return `202` with a run ID and scope. Add a scoped status endpoint returning state, last success, counts and a safe error code. Reject a refresh when the actor no longer has access; rate-limit repeated clicks while a matching run is active.

On the personal GitHub page, show **Refresh all**, per-repository **Refresh**, per-list **Refresh issues / PRs / comments / reviews / projects**, and **Refresh this item** for each issue, PR, comment, review and project item where GitHub supports a direct lookup. Keep the project Admin's **Poll GitHub now**, but make it invoke the canonical issue sync plus project materialization. Display one item per canonical ID and one result for a PR that appears in both the issues and PR endpoints. Show queued, running, completed and failed states and last successful sync time.

## Migration and rollout

1. Add new tables, FKs, unique indexes and grants. Add the nullable native work-item reference and necessary read views/API joins. Keep the existing paths running during backfill.
2. Backfill repositories by GitHub ID. Backfill issues, PRs, comments and reviews from existing `external_records`, choosing the latest verified provider version for each GitHub ID. Build native work-item links. Detect conflicting rows and resolve them explicitly; never silently choose one when identity or content differs.
3. Compare canonical counts and identities with legacy records, check every mapped native item, and verify user/project visibility. Switch reads and writes to the canonical layer behind a rollout flag.
4. Switch login triggers, scheduled polling, webhooks and manual refresh to the new worker. Stop the old project poller only after its replacement successfully reconciles the same repositories.
5. Remove duplicate **active** provider payloads from `external_records` and GitHub-origin `work.work_comments` after the mapping and audit checks pass. Retain only linkage/baseline fields needed by native conflict handling, or replace those with a dedicated mapping table. Retire old full-payload archives according to the existing retention policy; preserve audit history and backups.

## Acceptance checks

- Two users with access to one repository produce one repository and one row per GitHub issue/PR/comment/review, plus two access rows.
- Repeated login, webhook delivery and manual refresh do not create a second current provider row or a second visible list item.
- A PR returned by the issues endpoint and the pulls endpoint remains one canonical PR.
- An access change observed through GitHub verification, webhook or complete discovery blocks cached reads; a failed discovery never revokes valid access. If immediate revocation is required, test live verification on every cached read.
- An interrupted page leaves the prior completed cursor intact; retry resumes without duplication.
- A project-mapped GitHub issue appears once as a native ticket, and personal GitHub views reference the same provider record.
- Existing native-only tickets, comments, outbound writes, conflict resolution and organization/project permissions still work.

## Main implementation risk

The native ticket importer currently assumes every GitHub issue has its own `external_records` row and copied `work_items` fields. Replacing that assumption touches ticket reads, edits, outbound sync, conflict handling, dashboards and review evidence. Implement the canonical write path and migration checks before removing old records. Exact physical elimination of historical copies in backups or audit logs is outside the current-record invariant and should follow retention policy.
