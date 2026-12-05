"""Retain issue metadata independently from the GitHub conflict baseline."""

from alembic import op

revision = "0018_sprint_progress"
down_revision = "0017_merge_native_sprint_heads"


def upgrade():
    op.execute("""
        ALTER TABLE integration.external_records ADD COLUMN sprint_facts jsonb NOT NULL DEFAULT '{}'::jsonb;
        GRANT UPDATE (sprint_facts) ON integration.external_records TO acuity_worker;
        GRANT SELECT ON work.work_links TO acuity_worker;
        GRANT SELECT (item_id) ON work.work_entries TO acuity_worker;
        GRANT SELECT (calendar_id) ON people.projects TO acuity_worker;
        CREATE VIEW work.v_sprint_github_identities WITH (security_barrier=true) AS
            SELECT m.project_id,e.external_account_id AS github_id,e.connection_id,e.user_id,u.display_name
            FROM integration.external_identities e JOIN people.users u ON u.id=e.user_id
            JOIN people.memberships m ON m.user_id=u.id AND m.project_id IS NOT NULL
            WHERE e.verified_at IS NOT NULL AND tstzrange(m.valid_from,m.valid_to,'[)') @> now()
            UNION
            SELECT m.project_id,g.github_id::text,NULL::uuid,g.user_id,u.display_name
            FROM integration.github_users g JOIN people.users u ON u.id=g.user_id
            JOIN people.memberships m ON m.user_id=u.id AND m.project_id IS NOT NULL
            WHERE tstzrange(m.valid_from,m.valid_to,'[)') @> now();
        GRANT SELECT ON work.v_sprint_github_identities TO acuity_api,acuity_worker
    """)


def downgrade():
    op.execute("""
        REVOKE SELECT (calendar_id) ON people.projects FROM acuity_worker;
        REVOKE SELECT (item_id) ON work.work_entries FROM acuity_worker;
        REVOKE SELECT ON work.work_links FROM acuity_worker;
        DROP VIEW work.v_sprint_github_identities;
        ALTER TABLE integration.external_records DROP COLUMN sprint_facts
    """)
