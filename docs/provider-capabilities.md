# Provider capabilities

| Mode | Read | Create | Update | Sync | External network |
| --- | --- | --- | --- | --- | --- |
| Manual | Local projects/tickets | Native ticket | Version checked native ticket | Not applicable | Never |
| Simulated GitHub fixture | Seeded tickets and connection metadata | Unsupported | Queue permitted ticket fields; apply on explicit sync | Local synthetic record reconciliation | Never |
| Real GitHub | Unsupported | Unsupported | Unsupported | Unsupported | Disabled |
| Jira, Azure DevOps | Unsupported | Unsupported | Unsupported | Unsupported | Disabled |

The simulated update path checks an active project scope, verified synthetic provider identity, connection capability, and local ticket version. It records a pending command before changing visible state. Sync compares local and synthetic remote versions, then marks commands applied or conflicted. It does not implement webhooks, pagination, installation OAuth, provider rate limits, or real external writes. No credentials are stored in the seed.

