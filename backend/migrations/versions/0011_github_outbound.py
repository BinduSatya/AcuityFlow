"""Bind outbound GitHub issues to native work and recheck the initiating actor."""

from alembic import op

revision = "0011_github_outbound"
down_revision = "0010_github_poll"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE integration.external_records ADD COLUMN issue_number bigint
            CHECK (issue_number IS NULL OR (kind='issue' AND issue_number>0))
    """)
    op.execute("""
        UPDATE integration.external_records r
        SET issue_number=(i.details->>'github_issue_number')::bigint
        FROM work.work_items i
        WHERE r.kind='issue' AND i.id=r.item_id
            AND jsonb_typeof(i.details->'github_issue_number')='number'
            AND i.details->>'github_issue_number' ~ '^[1-9][0-9]{0,17}$'
    """)
    op.execute("""
        CREATE UNIQUE INDEX github_issue_bound_item ON integration.external_records
            (connection_id,item_id) WHERE kind='issue' AND item_id IS NOT NULL
    """)
    op.execute("""
        CREATE FUNCTION integration.github_actor_can_write(actor uuid, item uuid, connection uuid)
        RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog
        AS $$
            SELECT EXISTS (
                SELECT FROM people.users u
                JOIN work.work_items i ON i.id=item AND i.kind='ticket'
                JOIN people.projects p ON p.id=i.project_id AND p.status='active'
                JOIN integration.external_links l
                    ON l.kind='project_repository' AND l.project_id=p.id
                JOIN integration.external_records r
                    ON r.id=l.source_id AND r.kind='repository' AND r.state='active'
                        AND r.project_id=l.project_id
                JOIN integration.connections c
                    ON c.id=r.connection_id AND c.id=connection
                        AND c.provider='github' AND c.state='active'
                        AND c.sync_config->'write_enabled'='true'::jsonb
                WHERE u.id=actor AND u.status='active'
                    AND people.has_permission(actor,'work.write')
                    AND (
                        people.has_role(actor,'ADMIN',transaction_timestamp())
                        OR EXISTS (
                            SELECT FROM people.memberships m
                            WHERE m.user_id=actor AND m.project_id=p.id
                                AND tstzrange(m.valid_from,m.valid_to,'[)')
                                    @> transaction_timestamp()
                                AND (
                                    i.creator_id=actor
                                    OR (m.role='manager' AND people.has_role(
                                        actor,'MANAGER',transaction_timestamp()))
                                    OR EXISTS (
                                        SELECT FROM work.work_assignments a
                                        WHERE a.item_id=i.id AND a.user_id=actor
                                            AND tstzrange(a.valid_from,a.valid_to,'[)')
                                                @> transaction_timestamp()
                                    )
                                )
                        )
                    )
            )
        $$
    """)
    op.execute("""
        REVOKE ALL ON FUNCTION integration.github_actor_can_write(uuid,uuid,uuid) FROM PUBLIC
    """)
    op.execute("""
        GRANT EXECUTE ON FUNCTION integration.github_actor_can_write(uuid,uuid,uuid)
            TO acuity_api,acuity_worker
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION integration.github_actor_can_write(uuid,uuid,uuid)")
    op.execute("DROP INDEX integration.github_issue_bound_item")
    op.execute("ALTER TABLE integration.external_records DROP COLUMN issue_number")
