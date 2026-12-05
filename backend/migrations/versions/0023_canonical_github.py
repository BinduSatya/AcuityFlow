"""Canonical GitHub objects, per-user access, and independent sync cursors."""

from alembic import op

revision = "0023_canonical_github"
down_revision = "0022_merge_chat_integration"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE integration.github_repositories (
            github_id bigint PRIMARY KEY CHECK (github_id > 0),
            node_id text UNIQUE,
            full_name text NOT NULL,
            owner_login text NOT NULL,
            private boolean NOT NULL DEFAULT false,
            has_issues boolean NOT NULL DEFAULT true,
            html_url text,
            provider_updated_at timestamptz,
            synced_at timestamptz NOT NULL DEFAULT now(),
            data jsonb NOT NULL DEFAULT '{}'::jsonb
        );
        CREATE TABLE integration.github_items (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            repository_id bigint NOT NULL REFERENCES integration.github_repositories(github_id),
            number bigint NOT NULL CHECK (number > 0),
            kind text NOT NULL CHECK (kind IN ('issue','pull_request')),
            github_issue_id bigint UNIQUE CHECK (github_issue_id > 0),
            github_pull_id bigint UNIQUE CHECK (github_pull_id > 0),
            title text NOT NULL,
            body text,
            state text NOT NULL,
            author_github_id bigint,
            provider_updated_at timestamptz,
            created_at timestamptz,
            synced_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz,
            data jsonb NOT NULL DEFAULT '{}'::jsonb,
            UNIQUE (repository_id, number),
            CHECK (github_issue_id IS NOT NULL OR github_pull_id IS NOT NULL)
        );
        CREATE TABLE integration.github_comments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            item_id uuid NOT NULL REFERENCES integration.github_items(id),
            github_id bigint NOT NULL CHECK (github_id > 0),
            kind text NOT NULL CHECK (kind IN ('conversation','review')),
            review_github_id bigint,
            author_github_id bigint,
            author_login text,
            body text NOT NULL,
            created_at timestamptz,
            provider_updated_at timestamptz,
            synced_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz,
            data jsonb NOT NULL DEFAULT '{}'::jsonb,
            UNIQUE (kind, github_id)
        );
        CREATE TABLE integration.github_reviews (
            github_id bigint PRIMARY KEY CHECK (github_id > 0),
            item_id uuid NOT NULL REFERENCES integration.github_items(id),
            reviewer_github_id bigint,
            reviewer_login text,
            state text NOT NULL,
            body text,
            submitted_at timestamptz,
            provider_updated_at timestamptz,
            synced_at timestamptz NOT NULL DEFAULT now(),
            data jsonb NOT NULL DEFAULT '{}'::jsonb
        );
        CREATE TABLE integration.github_projects (
            node_id text PRIMARY KEY,
            owner_login text,
            title text NOT NULL,
            provider_updated_at timestamptz,
            synced_at timestamptz NOT NULL DEFAULT now(),
            data jsonb NOT NULL DEFAULT '{}'::jsonb
        );
        CREATE TABLE integration.github_project_items (
            node_id text PRIMARY KEY,
            project_node_id text NOT NULL REFERENCES integration.github_projects(node_id),
            item_id uuid REFERENCES integration.github_items(id),
            title text,
            provider_updated_at timestamptz,
            synced_at timestamptz NOT NULL DEFAULT now(),
            data jsonb NOT NULL DEFAULT '{}'::jsonb
        );
        CREATE TABLE integration.github_repository_access (
            user_id uuid NOT NULL REFERENCES people.users(id) ON DELETE CASCADE,
            repository_id bigint NOT NULL REFERENCES integration.github_repositories(github_id),
            installation_id bigint NOT NULL,
            active boolean NOT NULL DEFAULT true,
            verified_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, repository_id)
        );
        CREATE TABLE integration.github_project_access (
            user_id uuid NOT NULL REFERENCES people.users(id) ON DELETE CASCADE,
            project_node_id text NOT NULL REFERENCES integration.github_projects(node_id),
            active boolean NOT NULL DEFAULT true,
            verified_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, project_node_id)
        );
        CREATE TABLE integration.github_sync_state (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            scope_kind text NOT NULL CHECK (scope_kind IN ('user','repository','project')),
            scope_key text NOT NULL,
            data_type text NOT NULL,
            cursor_at timestamptz,
            last_full_at timestamptz,
            last_success_at timestamptz,
            last_error text,
            active_run_id uuid,
            UNIQUE (scope_kind, scope_key, data_type)
        );
        ALTER TABLE work.work_items ADD COLUMN github_item_id uuid
            REFERENCES integration.github_items(id);
        CREATE UNIQUE INDEX github_item_native_ticket_uq ON work.work_items(github_item_id)
            WHERE github_item_id IS NOT NULL;
        CREATE INDEX github_items_repo_kind_updated ON integration.github_items
            (repository_id, kind, provider_updated_at DESC);
        CREATE INDEX github_comments_item_updated ON integration.github_comments
            (item_id, provider_updated_at DESC);
        CREATE INDEX github_access_user_active ON integration.github_repository_access
            (user_id, repository_id) WHERE active;
        CREATE INDEX github_sync_jobs_active ON ops.jobs
            ((payload->>'user_id'), (payload->>'data_type'))
            WHERE kind='scheduled' AND payload->>'task'='canonical_github_sync'
              AND state IN ('pending','running');
    """)
    tables = (
        "github_repositories", "github_items", "github_comments", "github_reviews",
        "github_projects", "github_project_items", "github_repository_access",
        "github_project_access", "github_sync_state",
    )
    for table in tables:
        op.execute(f"GRANT SELECT ON integration.{table} TO acuity_api, acuity_worker")
        op.execute(f"GRANT INSERT, UPDATE ON integration.{table} TO acuity_worker")
    op.execute("GRANT INSERT ON integration.github_sync_state TO acuity_api")
    op.execute("GRANT SELECT, UPDATE ON integration.github_users TO acuity_worker")
    op.execute("GRANT UPDATE (github_item_id) ON work.work_items TO acuity_worker")
    # Backfill provider identity and native linkage. The legacy rows stay in use until
    # their readers and writers have been switched to the canonical tables.
    op.execute("""
        INSERT INTO integration.github_repositories
            (github_id,full_name,owner_login,private,synced_at)
        SELECT DISTINCT ON (r.external_id::bigint) r.external_id::bigint, r.title,
            split_part(r.title,'/',1), false, r.synced_at
        FROM integration.external_records r
        JOIN integration.connections c ON c.id=r.connection_id AND c.provider='github'
        WHERE r.kind='repository' AND r.external_id ~ '^[1-9][0-9]*$'
          AND r.title LIKE '%/%'
        ORDER BY r.external_id::bigint, r.synced_at DESC
        ON CONFLICT (github_id) DO NOTHING;
        INSERT INTO integration.github_items
            (repository_id,number,kind,github_issue_id,title,body,state,
             provider_updated_at,synced_at)
        SELECT DISTINCT ON (r.external_id::bigint) repo.external_id::bigint,
            r.issue_number, 'issue', r.external_id::bigint, r.title,
            r.data->>'description', r.state, r.provider_updated_at, r.synced_at
        FROM integration.external_records r
        JOIN integration.external_records repo ON repo.id=r.parent_id
        JOIN integration.github_repositories gr ON gr.github_id=repo.external_id::bigint
        WHERE r.kind='issue' AND r.external_id ~ '^[1-9][0-9]*$'
          AND repo.external_id ~ '^[1-9][0-9]*$' AND r.issue_number > 0
          AND r.title IS NOT NULL AND r.state IS NOT NULL
        ORDER BY r.external_id::bigint, r.provider_updated_at DESC NULLS LAST, r.synced_at DESC
        ON CONFLICT (repository_id,number) DO NOTHING;
        UPDATE work.work_items w SET github_item_id=i.id
        FROM integration.external_records r
        JOIN integration.external_records repo ON repo.id=r.parent_id
        JOIN integration.github_items i ON i.repository_id=repo.external_id::bigint
            AND i.github_issue_id=r.external_id::bigint
        WHERE r.kind='issue' AND r.item_id=w.id AND w.github_item_id IS NULL
          AND r.external_id ~ '^[1-9][0-9]*$'
          AND repo.external_id ~ '^[1-9][0-9]*$';
        INSERT INTO integration.github_comments
            (item_id,github_id,kind,author_login,body,created_at,
             provider_updated_at,synced_at,deleted_at)
        SELECT DISTINCT ON (r.external_id::bigint) i.id, r.external_id::bigint,
            'conversation', e.login, c.body, c.posted_at,
            r.provider_updated_at, r.synced_at,
            CASE WHEN r.state='deleted' THEN r.synced_at END
        FROM integration.external_records r
        JOIN integration.external_records issue ON issue.id=r.parent_id
        JOIN integration.external_records repo ON repo.id=issue.parent_id
        JOIN integration.github_items i ON i.repository_id=repo.external_id::bigint
            AND i.github_issue_id=issue.external_id::bigint
        JOIN work.work_comments c ON c.id=r.comment_id
        LEFT JOIN integration.external_identities e ON e.id=r.author_identity_id
        WHERE r.kind='comment' AND r.external_id ~ '^[1-9][0-9]*$'
          AND issue.external_id ~ '^[1-9][0-9]*$'
          AND repo.external_id ~ '^[1-9][0-9]*$'
        ORDER BY r.external_id::bigint, r.provider_updated_at DESC NULLS LAST,
                 r.synced_at DESC
        ON CONFLICT (kind,github_id) DO NOTHING;
    """)


def downgrade() -> None:
    op.execute("REVOKE SELECT, UPDATE ON integration.github_users FROM acuity_worker")
    op.execute("DROP INDEX ops.github_sync_jobs_active")
    op.execute("ALTER TABLE work.work_items DROP COLUMN github_item_id")
    for table in (
        "github_sync_state", "github_project_access", "github_repository_access",
        "github_project_items", "github_projects", "github_reviews", "github_comments",
        "github_items", "github_repositories",
    ):
        op.execute(f"DROP TABLE integration.{table}")
