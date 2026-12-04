# Provider capabilities

| Mode | Read | Create | Update | Sync | External network |
| --- | --- | --- | --- | --- | --- |
| Manual | Local projects/tickets | Native ticket | Version checked native ticket | Not applicable | Never |
| Simulated GitHub fixture | Seeded tickets and connection metadata | Unsupported | Queue permitted ticket fields; apply on explicit sync | Local synthetic record reconciliation | Never |
| Real GitHub repository | Issue import through the REST API; signed issue webhooks | Unsupported | Unsupported | Full issue sweep, capped at 1,000 issues | Opt in with `GITHUB_TOKEN` and `GITHUB_WEBHOOK_SECRET` |
| Jira, Azure DevOps | Unsupported | Unsupported | Unsupported | Unsupported | Disabled |

The simulated update path checks an active project scope, verified synthetic provider identity, connection capability, and local ticket version. It records a pending command before changing visible state. Sync compares local and synthetic remote versions, then marks commands applied or conflicted. It never makes external requests.

The opt-in GitHub adapter uses a server-side token to verify and connect a repository to a GitHub project. Sync paginates repository issues, excludes pull requests, and versions imported tickets. The webhook endpoint verifies `X-Hub-Signature-256`, checks the repository ID, and deduplicates delivery IDs. No credentials are stored in the seed or runtime JSON. Installation OAuth, provider writes, PR import, detailed rate-limit recovery, and a reconciliation queue beyond the bounded full sweep remain open.

