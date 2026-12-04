# Provider capabilities

| Mode | Read | Create | Update | Sync | External network |
| --- | --- | --- | --- | --- | --- |
| Manual | Local projects/tickets | Native ticket | Version checked native ticket | Not applicable | Never |
| Simulated GitHub fixture | Seeded tickets and connection metadata | Unsupported | Queue permitted ticket fields; apply on explicit sync | Local synthetic record reconciliation | Never |
| GitHub repository | Issue import and signed issue webhooks | Native issue when writes are enabled | Title, description and open/closed state when writes are enabled | Repository issue sweep, capped at 1,000 entries | Server token for API calls and webhook secret for inbound events |
| Jira, Azure DevOps | Unsupported | Unsupported | Unsupported | Unsupported | Disabled |

The simulated update path checks an active project scope, verified synthetic provider identity, connection capability, and local ticket version. It records a pending command before changing visible state. Sync compares local and synthetic remote versions, then marks commands applied or conflicted. It never makes external requests.

The GitHub adapter imports issues, skips pull requests in the ticket mirror, and versions changed tickets. Webhooks check the signature and repository ID and deduplicate delivery IDs. New GitHub App user connections use the acting person's delegated token for issue writes. The separate GitHub workspace offers direct issue and PR actions. PR import into AcuityFlow tickets and incremental polling remain open. See [GitHub App setup](github-sign-in.md).

## Legacy shared-token GitHub issue writes

1. Set `GITHUB_TOKEN` on the backend. Use a sandbox repository and a token with repository metadata read and issue write permissions. Set `GITHUB_WEBHOOK_SECRET` when configuring webhooks. GitHub records mutations under the server credential. AcuityFlow records the acting employee in local ticket and audit events.
2. As the assigned project manager or an organisation Admin, call `POST /api/v1/integrations/github` with `project_id`, `owner`, `repo`, and `enable_writes: true`. Omitting the flag creates a read-only connection. `GET /api/v1/integrations` reports the resulting capability.
3. Link the employee's own GitHub account through `PUT /api/v1/integrations/{connection_id}/identities/{employee_id}` with `login` and a short-lived user `proof_token`. The backend verifies the login and stable account ID with GitHub's authenticated user endpoint and discards the token. An Admin may attest a project employee's link using the same proof. Use HTTPS outside loopback. Every issue write checks the linked ID and current repository collaborator permission.
4. Create an issue through `POST /api/v1/tickets` with `project_id`, `connection_id`, `title`, optional `description`, and a unique `Idempotency-Key` header. Send the same key and fields on retries. An unknown result stays pending to prevent a duplicate remote issue. Run integration sync or deliver the signed issue webhook to recover a successful creation. Recovery uses the correlation marker in the GitHub issue body. Preserve the marker after a timeout until reconciliation. If no issue can be found, verify the provider state before deliberately issuing a new key.
5. Apply an authorized update with `PATCH /api/v1/tickets/{ticket_id}`, the current `version`, and `title`, `description`, or status `TODO` (open) or `DONE` (closed). A contributor must own or be assigned the ticket. The backend rejects unmapped fields and states, checks the latest provider record, and sends an ETag precondition when available. GitHub's confirmed response supplies the canonical fields and timestamp. A stale version, pending acknowledgement, or conflicting remote change is surfaced to the caller. Refresh after an ambiguous update.

Repository permissions and issue fields follow GitHub's [collaborator permissions](https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user) and [issues API](https://docs.github.com/en/rest/issues/issues). Provider endpoint tests use an HTTP transport controlled by the test suite. A live write on the team's sandbox requires a writable repository, server credentials, and an employee who can prove account control.

