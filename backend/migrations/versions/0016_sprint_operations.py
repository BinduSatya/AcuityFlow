"""Store sprint scope lineage, immutable snapshots, and native work entry history."""

from alembic import op

revision = "0016_sprint_operations"
down_revision = "0015_merge_ticket_delivery"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE work.sprints ADD COLUMN planning_baseline jsonb;
        ALTER TABLE work.sprint_items
            ADD COLUMN estimate_minutes integer CHECK (estimate_minutes>=0),
            ADD COLUMN predecessor_id uuid,
            ADD COLUMN entry_kind text NOT NULL DEFAULT 'added'
                CHECK (entry_kind IN ('added','moved','carried')),
            ADD CONSTRAINT sprint_scope_identity UNIQUE (id,project_id,item_id),
            ADD FOREIGN KEY (predecessor_id,project_id,item_id)
                REFERENCES work.sprint_items(id,project_id,item_id),
            ADD CHECK ((predecessor_id IS NULL)=(entry_kind='added'));
        CREATE UNIQUE INDEX sprint_open_carry ON work.sprint_items(predecessor_id)
            WHERE entry_kind='carried' AND removed_at IS NULL;
        ALTER TABLE work.work_entries DROP CONSTRAINT work_entries_kind_check;
        ALTER TABLE work.work_entries ADD CONSTRAINT work_entries_kind_check
            CHECK (kind IN ('worklog','checkin','leave','allocation','attendance'));
        GRANT UPDATE (name,start_date,end_date,capacity_rules,planning_baseline) ON work.sprints TO acuity_api;
        GRANT UPDATE (estimate_minutes) ON work.sprint_items TO acuity_api;
        GRANT UPDATE (details,minutes,business_date) ON work.work_entries TO acuity_api;
        CREATE VIEW work.v_work_entry_history WITH (security_barrier=true) AS
            SELECT id,entity_id,event_type,actor_id,occurred_at,reason,before_data,after_data
            FROM ops.history WHERE entity_kind='work_entry';
        GRANT SELECT ON work.v_work_entry_history TO acuity_api;
        CREATE VIEW work.v_verified_pr_reviews WITH (security_barrier=true) AS
            SELECT r.project_id,r.occurred_at,e.user_id AS reviewer_id
            FROM integration.external_records r JOIN integration.external_identities e
                ON e.id=r.author_identity_id AND e.connection_id=r.connection_id
            WHERE r.kind='pr_review' AND e.verified_at IS NOT NULL AND e.user_id IS NOT NULL;
        GRANT SELECT ON work.v_verified_pr_reviews TO acuity_api;
        CREATE FUNCTION work.reject_snapshot_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Sprint snapshots are immutable' USING ERRCODE='23514';
        END;
        $$;
        CREATE TRIGGER sprint_snapshot_immutable BEFORE UPDATE OR DELETE ON work.sprint_snapshots
            FOR EACH ROW EXECUTE FUNCTION work.reject_snapshot_mutation()
    """)


def downgrade() -> None:
    op.execute("""
        DROP TRIGGER sprint_snapshot_immutable ON work.sprint_snapshots;
        DROP FUNCTION work.reject_snapshot_mutation();
        DROP VIEW work.v_verified_pr_reviews;
        DROP VIEW work.v_work_entry_history;
        REVOKE UPDATE (details,minutes,business_date) ON work.work_entries FROM acuity_api;
        REVOKE UPDATE (estimate_minutes) ON work.sprint_items FROM acuity_api;
        REVOKE UPDATE (name,start_date,end_date,capacity_rules,planning_baseline) ON work.sprints FROM acuity_api;
        ALTER TABLE work.work_entries DROP CONSTRAINT work_entries_kind_check;
        ALTER TABLE work.work_entries ADD CONSTRAINT work_entries_kind_check
            CHECK (kind IN ('worklog','checkin','leave','allocation'));
        DROP INDEX work.sprint_open_carry;
        ALTER TABLE work.sprint_items DROP COLUMN predecessor_id, DROP COLUMN entry_kind,
            DROP COLUMN estimate_minutes, DROP CONSTRAINT sprint_scope_identity;
        ALTER TABLE work.sprints DROP COLUMN planning_baseline
    """)
