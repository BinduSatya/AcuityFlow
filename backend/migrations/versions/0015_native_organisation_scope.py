"""Add an explicit organisation boundary to native identity and projects."""

from alembic import op

revision = "0015_native_organisation_scope"
down_revision = "0014_daily_email_reports"

DEFAULT_ORG = "00000000-0000-4000-8000-000000000001"


def upgrade() -> None:
    op.execute(
        """CREATE TABLE people.organisations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            slug text NOT NULL UNIQUE,
            name text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT transaction_timestamp(),
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive'))
        )"""
    )
    op.execute(
        "INSERT INTO people.organisations (id,slug,name) VALUES "
        f"('{DEFAULT_ORG}'::uuid,'default','Default organisation')"
    )
    for table in ("users", "org_units", "projects", "memberships", "roles"):
        op.execute(
            f"ALTER TABLE people.{table} ADD COLUMN organisation_id uuid NOT NULL "
            f"DEFAULT '{DEFAULT_ORG}'::uuid"
        )
        op.execute(
            f"ALTER TABLE people.{table} ADD CONSTRAINT {table}_organisation_fk "
            "FOREIGN KEY (organisation_id) REFERENCES people.organisations(id) ON DELETE RESTRICT"
        )
        op.execute(
            f"ALTER TABLE people.{table} ADD CONSTRAINT {table}_organisation_id_uq "
            f"UNIQUE (organisation_id,id)"
        )
    for table in ("user_roles", "role_permissions"):
        op.execute(
            f"ALTER TABLE people.{table} ADD COLUMN organisation_id uuid NOT NULL "
            f"DEFAULT '{DEFAULT_ORG}'::uuid"
        )
        op.execute(
            f"ALTER TABLE people.{table} ADD CONSTRAINT {table}_organisation_fk "
            "FOREIGN KEY (organisation_id) REFERENCES people.organisations(id) ON DELETE RESTRICT"
        )
        op.execute(
            f"ALTER TABLE people.{table} ADD CONSTRAINT {table}_organisation_id_uq "
            f"UNIQUE (organisation_id,id)"
        )
    for table in ("review_templates", "review_cycles", "reviews"):
        op.execute(
            f"ALTER TABLE review.{table} ADD COLUMN organisation_id uuid NOT NULL "
            f"DEFAULT '{DEFAULT_ORG}'::uuid"
        )
        op.execute(
            f"ALTER TABLE review.{table} ADD CONSTRAINT {table}_organisation_fk "
            "FOREIGN KEY (organisation_id) REFERENCES people.organisations(id) ON DELETE RESTRICT"
        )
        op.execute(
            f"ALTER TABLE review.{table} ADD CONSTRAINT {table}_organisation_id_uq "
            f"UNIQUE (organisation_id,id)"
        )
    op.execute(
        "ALTER TABLE review.review_templates DROP CONSTRAINT review_templates_template_key_revision_key"
    )
    op.execute(
        "ALTER TABLE review.review_templates ADD CONSTRAINT review_templates_org_revision_uq UNIQUE (organisation_id,template_key,revision)"
    )
    op.execute(
        "ALTER TABLE review.review_cycles ADD CONSTRAINT review_cycles_org_template_fk FOREIGN KEY (organisation_id,template_id) REFERENCES review.review_templates(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE review.review_cycles ADD CONSTRAINT review_cycles_org_creator_fk FOREIGN KEY (organisation_id,created_by) REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE review.reviews ADD CONSTRAINT reviews_org_cycle_fk FOREIGN KEY (organisation_id,cycle_id) REFERENCES review.review_cycles(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE review.reviews ADD CONSTRAINT reviews_org_employee_fk FOREIGN KEY (organisation_id,employee_id) REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE review.reviews ADD CONSTRAINT reviews_org_admin_fk FOREIGN KEY (organisation_id,admin_id) REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.users ADD CONSTRAINT users_org_id_uq UNIQUE (organisation_id, employee_no)"
    )
    op.execute(
        "ALTER TABLE people.projects ADD CONSTRAINT projects_org_code_uq UNIQUE (organisation_id, code)"
    )
    op.execute("ALTER TABLE people.users DROP CONSTRAINT users_employee_no_key")
    op.execute("ALTER TABLE people.org_units DROP CONSTRAINT org_units_kind_code_key")
    op.execute(
        "ALTER TABLE people.org_units ADD CONSTRAINT org_units_org_kind_code_uq UNIQUE (organisation_id,kind,code)"
    )
    op.execute("ALTER TABLE people.projects DROP CONSTRAINT projects_code_key")
    op.execute("ALTER TABLE people.roles DROP CONSTRAINT roles_code_key")
    op.execute(
        "ALTER TABLE people.roles ADD CONSTRAINT roles_org_code_uq UNIQUE (organisation_id,code)"
    )
    op.execute(
        "ALTER TABLE people.user_roles ADD CONSTRAINT user_roles_org_user_fk FOREIGN KEY (organisation_id,user_id) REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.user_roles ADD CONSTRAINT user_roles_org_role_fk FOREIGN KEY (organisation_id,role_id) REFERENCES people.roles(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.user_roles ADD CONSTRAINT user_roles_org_assigner_fk FOREIGN KEY (organisation_id,assigned_by) REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.role_permissions ADD CONSTRAINT role_permissions_org_role_fk FOREIGN KEY (organisation_id,role_id) REFERENCES people.roles(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.role_permissions ADD CONSTRAINT role_permissions_org_granter_fk FOREIGN KEY (organisation_id,granted_by) REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.users ADD CONSTRAINT users_org_designation_fk "
        "FOREIGN KEY (organisation_id,designation_id) "
        "REFERENCES people.org_units(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.org_units ADD CONSTRAINT org_units_org_parent_fk "
        "FOREIGN KEY (organisation_id,parent_id) "
        "REFERENCES people.org_units(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.projects ADD CONSTRAINT projects_org_department_fk "
        "FOREIGN KEY (organisation_id,department_id) "
        "REFERENCES people.org_units(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.memberships ADD CONSTRAINT memberships_org_user_fk "
        "FOREIGN KEY (organisation_id,user_id) "
        "REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.memberships ADD CONSTRAINT memberships_org_actor_fk "
        "FOREIGN KEY (organisation_id,actor_id) "
        "REFERENCES people.users(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.memberships ADD CONSTRAINT memberships_org_unit_fk "
        "FOREIGN KEY (organisation_id,unit_id) "
        "REFERENCES people.org_units(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute(
        "ALTER TABLE people.memberships ADD CONSTRAINT memberships_org_project_fk "
        "FOREIGN KEY (organisation_id,project_id) "
        "REFERENCES people.projects(organisation_id,id) ON DELETE RESTRICT"
    )
    op.execute("GRANT SELECT ON people.organisations TO acuity_api")
    op.execute("GRANT SELECT, INSERT ON people.organisations TO acuity_migrate")


def downgrade() -> None:
    for constraint in (
        "reviews_org_admin_fk",
        "reviews_org_employee_fk",
        "reviews_org_cycle_fk",
        "review_cycles_org_creator_fk",
        "review_cycles_org_template_fk",
        "memberships_org_project_fk",
        "memberships_org_unit_fk",
        "memberships_org_actor_fk",
        "role_permissions_org_granter_fk",
        "role_permissions_org_role_fk",
        "user_roles_org_assigner_fk",
        "user_roles_org_role_fk",
        "user_roles_org_user_fk",
        "memberships_org_user_fk",
        "projects_org_department_fk",
        "org_units_org_parent_fk",
        "users_org_designation_fk",
        "org_units_org_kind_code_uq",
        "projects_org_code_uq",
        "users_org_id_uq",
        "roles_org_code_uq",
        "roles_organisation_id_uq",
        "reviews_organisation_id_uq",
        "review_cycles_organisation_id_uq",
        "review_templates_organisation_id_uq",
        "reviews_organisation_fk",
        "review_cycles_organisation_fk",
        "review_templates_organisation_fk",
        "review_templates_org_revision_uq",
        "role_permissions_organisation_id_uq",
        "user_roles_organisation_id_uq",
        "memberships_organisation_id_uq",
        "projects_organisation_id_uq",
        "org_units_organisation_id_uq",
        "users_organisation_id_uq",
        "roles_organisation_fk",
        "role_permissions_organisation_fk",
        "user_roles_organisation_fk",
        "memberships_organisation_fk",
        "projects_organisation_fk",
        "org_units_organisation_fk",
        "users_organisation_fk",
    ):
        schema = (
            "review"
            if constraint.startswith(("reviews_", "review_cycles_", "review_templates_"))
            else "people"
        )
        table = (
            "reviews"
            if constraint.startswith("reviews_")
            else (
                "review_cycles"
                if constraint.startswith("review_cycles_")
                else "review_templates"
                if constraint.startswith("review_templates_")
                else "memberships"
                if constraint.startswith("memberships_")
                else (
                    "projects"
                    if constraint.startswith("projects_")
                    else "org_units"
                    if constraint.startswith("org_units_")
                    else "role_permissions"
                    if constraint.startswith("role_permissions_")
                    else "user_roles"
                    if constraint.startswith("user_roles_")
                    else "roles"
                    if constraint.startswith("roles_")
                    else "users"
                )
            )
        )
        op.execute(f"ALTER TABLE {schema}.{table} DROP CONSTRAINT {constraint}")
    op.execute("REVOKE SELECT ON people.organisations FROM acuity_api")
    op.execute("ALTER TABLE people.projects ADD CONSTRAINT projects_code_key UNIQUE (code)")
    op.execute(
        "ALTER TABLE people.org_units ADD CONSTRAINT org_units_kind_code_key UNIQUE (kind,code)"
    )
    op.execute("ALTER TABLE people.users ADD CONSTRAINT users_employee_no_key UNIQUE (employee_no)")
    op.execute("ALTER TABLE people.roles ADD CONSTRAINT roles_code_key UNIQUE (code)")
    op.execute(
        "ALTER TABLE review.review_templates ADD CONSTRAINT review_templates_template_key_revision_key UNIQUE (template_key,revision)"
    )
    for table in ("reviews", "review_cycles", "review_templates"):
        op.execute(f"ALTER TABLE review.{table} DROP COLUMN organisation_id")
    for table in (
        "role_permissions",
        "user_roles",
        "memberships",
        "projects",
        "org_units",
        "roles",
        "users",
    ):
        op.execute(f"ALTER TABLE people.{table} DROP COLUMN organisation_id")
    op.execute("DROP TABLE people.organisations")
