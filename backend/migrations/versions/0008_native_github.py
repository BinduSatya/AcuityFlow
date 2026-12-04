"""Grant native GitHub setup, durable import, and audit permissions."""

from alembic import op

revision = "0008_native_github"
down_revision = "0007_native_notifications"

RECORD_COLUMNS = (
    "title, state, provider_updated_at, synced_at, data, agreed_data, "
    "raw_payload_key, raw_payload_version, updated_at, version"
)


def upgrade() -> None:
    op.execute("GRANT USAGE ON SCHEMA integration TO acuity_api, acuity_worker")
    op.execute(
        "GRANT SELECT, INSERT ON integration.connections, integration.external_records, "
        "integration.external_links TO acuity_api"
    )
    op.execute(
        "GRANT SELECT ON integration.connections, integration.external_records, "
        "integration.external_links TO acuity_worker"
    )
    op.execute("GRANT UPDATE (last_success_at) ON integration.connections TO acuity_worker")
    op.execute("GRANT INSERT ON integration.external_records TO acuity_worker")
    op.execute(f"GRANT UPDATE ({RECORD_COLUMNS}) ON integration.external_records TO acuity_worker")
    op.execute("GRANT SELECT, INSERT ON work.work_items TO acuity_worker")
    op.execute(
        "GRANT UPDATE (title, description, status, closed_at, updated_at, version) "
        "ON work.work_items TO acuity_worker"
    )
    op.execute("GRANT INSERT (actor_id, reason, before_data) ON ops.history TO acuity_worker")
    op.execute(
        "GRANT UPDATE (agreed_data, updated_at, version) "
        "ON integration.external_records TO acuity_api"
    )
    op.execute("""
        CREATE FUNCTION integration.settle_github_conflict(
            target_job uuid, target_connection uuid, expected_version integer,
            choice text, resolver uuid
        ) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog
        AS $$
            WITH settled AS (
                UPDATE ops.jobs
                SET state = 'succeeded', completed_at = transaction_timestamp(),
                    updated_at = transaction_timestamp(), version = version + 1,
                    payload = payload || jsonb_build_object('resolution', choice, 'resolved_by', resolver)
                WHERE id = target_job AND connection_id = target_connection
                  AND kind = 'conflict' AND state = 'awaiting_resolution'
                  AND version = expected_version AND payload->>'schema' = 'relational'
                  AND split_part(dedupe_key, ':', 1) = 'native-github-conflict'
                  AND choice IN ('keep_local', 'use_provider')
                  AND EXISTS (
                      SELECT FROM people.users u WHERE u.id = resolver AND u.status = 'active'
                       AND people.has_role(resolver, 'ADMIN', transaction_timestamp())
                       AND people.has_permission(resolver, 'integration.manage')
                  )
                RETURNING id
            )
            SELECT EXISTS (SELECT FROM settled)
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION integration.settle_github_conflict(uuid, uuid, integer, text, uuid) "
        "FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION integration.settle_github_conflict(uuid, uuid, integer, text, uuid) "
        "TO acuity_api"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION integration.settle_github_conflict(uuid, uuid, integer, text, uuid)")
    op.execute(
        "REVOKE UPDATE (agreed_data, updated_at, version) "
        "ON integration.external_records FROM acuity_api"
    )
    op.execute("REVOKE INSERT (actor_id, reason, before_data) ON ops.history FROM acuity_worker")
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE (title, description, status, closed_at, updated_at, version) "
        "ON work.work_items FROM acuity_worker"
    )
    op.execute(
        f"REVOKE INSERT, UPDATE ({RECORD_COLUMNS}) ON integration.external_records FROM acuity_worker"
    )
    op.execute("REVOKE UPDATE (last_success_at) ON integration.connections FROM acuity_worker")
    op.execute(
        "REVOKE SELECT ON integration.connections, integration.external_records, "
        "integration.external_links FROM acuity_worker"
    )
    op.execute(
        "REVOKE SELECT, INSERT ON integration.connections, integration.external_records, "
        "integration.external_links FROM acuity_api"
    )
    op.execute("REVOKE USAGE ON SCHEMA integration FROM acuity_api, acuity_worker")
