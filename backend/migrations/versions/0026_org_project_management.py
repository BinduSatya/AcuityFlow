"""Editable organisation records and versioned company configuration."""

from alembic import op

revision = "0026_org_project_management"
down_revision = "0025_merge_review_github"


def upgrade() -> None:
    op.execute("ALTER TABLE people.memberships DROP CONSTRAINT membership_overlap")
    op.execute("ALTER TABLE people.memberships DROP CONSTRAINT one_department_at_a_time")
    op.execute("ALTER TABLE people.memberships ADD CONSTRAINT membership_overlap EXCLUDE USING gist (user_id WITH =, (coalesce(unit_id,project_id)) WITH =, role WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&)")
    op.execute("ALTER TABLE people.memberships ADD CONSTRAINT one_department_at_a_time EXCLUDE USING gist (user_id WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&) WHERE (unit_kind='department' AND role='member')")
    op.execute("""INSERT INTO people.memberships (organisation_id,user_id,unit_id,unit_kind,role,valid_from,actor_id)
       SELECT u.organisation_id,u.id,u.designation_id,'designation','member',u.created_at,u.id
       FROM people.users u WHERE u.designation_id IS NOT NULL
         AND NOT EXISTS (SELECT 1 FROM people.memberships m WHERE m.user_id=u.id AND m.unit_kind='designation')""")
    op.execute("ALTER TABLE people.projects ADD COLUMN description text")
    op.execute("ALTER TABLE people.projects ADD COLUMN starts_on date")
    op.execute("ALTER TABLE people.projects ADD COLUMN ends_on date")
    op.execute("ALTER TABLE people.projects ADD CONSTRAINT project_dates_order CHECK (ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on)")
    op.execute("ALTER TABLE ops.settings ADD COLUMN organisation_id uuid REFERENCES people.organisations(id) ON DELETE RESTRICT")
    op.execute("CREATE INDEX company_settings_org_effective_idx ON ops.settings (organisation_id, setting_key, revision DESC) WHERE kind='company'")
    op.execute("GRANT UPDATE (code, name, parent_id, status, updated_at, version) ON people.org_units TO acuity_api")
    op.execute("GRANT UPDATE (code, name, description, starts_on, ends_on, department_id, timezone, status, updated_at, version) ON people.projects TO acuity_api")
    op.execute("GRANT UPDATE (designation_id) ON people.users TO acuity_api")
    op.execute("GRANT UPDATE (name) ON people.organisations TO acuity_api")


def downgrade() -> None:
    op.execute("ALTER TABLE people.memberships DROP CONSTRAINT one_department_at_a_time")
    op.execute("ALTER TABLE people.memberships DROP CONSTRAINT membership_overlap")
    op.execute("ALTER TABLE people.memberships ADD CONSTRAINT membership_overlap EXCLUDE USING gist (user_id WITH =, (coalesce(unit_id,project_id)) WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&)")
    op.execute("ALTER TABLE people.memberships ADD CONSTRAINT one_department_at_a_time EXCLUDE USING gist (user_id WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&) WHERE (unit_kind='department')")
    op.execute("REVOKE UPDATE (name) ON people.organisations FROM acuity_api")
    op.execute("REVOKE UPDATE (designation_id) ON people.users FROM acuity_api")
    op.execute("REVOKE UPDATE (code, name, description, starts_on, ends_on, department_id, timezone, status, updated_at, version) ON people.projects FROM acuity_api")
    op.execute("REVOKE UPDATE (code, name, parent_id, status, updated_at, version) ON people.org_units FROM acuity_api")
    op.execute("DROP INDEX company_settings_org_effective_idx")
    op.execute("ALTER TABLE ops.settings DROP COLUMN organisation_id")
    op.execute("ALTER TABLE people.projects DROP CONSTRAINT project_dates_order")
    op.execute("ALTER TABLE people.projects DROP COLUMN ends_on")
    op.execute("ALTER TABLE people.projects DROP COLUMN starts_on")
    op.execute("ALTER TABLE people.projects DROP COLUMN description")
