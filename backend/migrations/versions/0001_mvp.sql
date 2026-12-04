-- Based on docs/AcuityFlow_EC2_RBAC_MVP_DDL_and_S3.txt.

-- The PostgreSQL container installs extensions before Alembic runs.

CREATE SCHEMA people;

CREATE SCHEMA work;

CREATE SCHEMA integration;

CREATE SCHEMA review;

CREATE SCHEMA intelligence;

CREATE SCHEMA ops;



CREATE TABLE people.users (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   employee_no text NOT NULL UNIQUE,
   email text,
   display_name text NOT NULL,
   status text NOT NULL,
   designation_id uuid,
   password_hash text,
   auth_subject text UNIQUE,
   last_login_at timestamptz
);

CREATE TABLE people.org_units (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   kind text NOT NULL CHECK (kind IN ('department','team','designation')),
   code text NOT NULL,
   name text NOT NULL,
   parent_id uuid,
   status text NOT NULL,
   UNIQUE (kind,code)
);

CREATE TABLE people.memberships (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   user_id uuid NOT NULL,
   unit_id uuid,
   project_id uuid,
   role text NOT NULL CHECK (role IN ('member','lead','manager')),
   valid_from timestamptz NOT NULL,
   valid_to timestamptz,
   actor_id uuid NOT NULL,
   end_reason text,
   CHECK (num_nonnulls(unit_id, project_id) = 1),
   CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE TABLE people.projects (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   department_id uuid NOT NULL,
   code text NOT NULL UNIQUE,
   name text NOT NULL,
   status text NOT NULL,
   timezone text NOT NULL,
   calendar_id uuid
);

CREATE TABLE people.handovers (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   project_id uuid,
   unit_id uuid,
   outgoing_id uuid NOT NULL,
   incoming_id uuid NOT NULL,
   requested_by uuid NOT NULL,
   accepted_at timestamptz,
   effective_at timestamptz,
   state text NOT NULL,
   reason text,
   CHECK (num_nonnulls(project_id, unit_id) = 1),
   CHECK (outgoing_id <> incoming_id)
);

CREATE TABLE people.handover_requirements (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   handover_id uuid NOT NULL,
   submission_id uuid NOT NULL,
   UNIQUE (handover_id,submission_id)
);

CREATE TABLE people.auth_tokens (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   user_id uuid NOT NULL,
   kind text NOT NULL CHECK (kind IN ('invite','session','reset')),
   token_hash text NOT NULL UNIQUE,
   expires_at timestamptz NOT NULL,
   revoked_at timestamptz,
   used_at timestamptz,
   invited_by uuid,
   details jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE work.work_items (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   project_id uuid NOT NULL,
   kind text NOT NULL CHECK (kind IN ('ticket','action')),
   title text NOT NULL,
   description text,
   status text NOT NULL,
   severity text,
   category_id uuid,
   creator_id uuid NOT NULL,
   due_date date,
   closed_at timestamptz,
   retro_id uuid,
   retro_entry_key text,
   details jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE work.work_assignments (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   item_id uuid NOT NULL,
   user_id uuid NOT NULL,
   assigned_by uuid NOT NULL,
   valid_from timestamptz NOT NULL,
   valid_to timestamptz,
   CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE TABLE work.work_links (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   item_id uuid NOT NULL,
   related_id uuid NOT NULL,
   kind text NOT NULL,
   UNIQUE (item_id,related_id,kind),
   CHECK (item_id <> related_id)
);

CREATE TABLE work.work_comments (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   item_id uuid NOT NULL,
   author_id uuid,
   external_author_id uuid,
   body text NOT NULL,
   posted_at timestamptz NOT NULL,
   edited_at timestamptz,
   source text NOT NULL,
   CHECK (num_nonnulls(author_id, external_author_id) >= 1)
);

CREATE TABLE work.sprints (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   project_id uuid NOT NULL,
   name text NOT NULL,
   start_date date NOT NULL,
   end_date date NOT NULL,
   state text NOT NULL,
   started_at timestamptz,
   closed_at timestamptz,
   capacity_rules jsonb NOT NULL DEFAULT '{}'::jsonb,
   CHECK (end_date >= start_date)
);

CREATE TABLE work.sprint_items (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   sprint_id uuid NOT NULL,
   item_id uuid NOT NULL,
   added_at timestamptz NOT NULL,
   removed_at timestamptz,
   initial_minutes integer NOT NULL,
   remaining_minutes integer NOT NULL,
   metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
   UNIQUE (sprint_id,item_id,added_at),
   CHECK (initial_minutes >= 0 AND remaining_minutes >= 0),
   CHECK (removed_at IS NULL OR removed_at > added_at)
);

CREATE TABLE work.work_entries (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   kind text NOT NULL CHECK (kind IN ('worklog','checkin','leave','allocation')),
   user_id uuid NOT NULL,
   project_id uuid,
   sprint_id uuid,
   item_id uuid,
   business_date date NOT NULL,
   minutes integer,
   state text NOT NULL,
   approved_by uuid,
   request_key uuid,
   notes text,
   details jsonb NOT NULL DEFAULT '{}'::jsonb,
   CHECK (minutes IS NULL OR minutes >= 0),
   CHECK (kind NOT IN ('worklog','checkin') OR project_id IS NOT NULL),
   CHECK (kind NOT IN ('worklog','leave','allocation') OR minutes IS NOT NULL),
   CHECK (kind <> 'allocation' OR sprint_id IS NOT NULL)
);

CREATE TABLE work.sprint_snapshots (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   sprint_id uuid NOT NULL,
   business_date date NOT NULL,
   user_id uuid,
   scope text NOT NULL,
   revision integer NOT NULL,
   completed_count integer NOT NULL,
   remaining_minutes integer NOT NULL,
   logged_minutes integer NOT NULL,
   capacity_minutes integer NOT NULL,
   metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
   UNIQUE NULLS NOT DISTINCT (sprint_id,business_date,user_id,scope,revision),
   CHECK (completed_count >= 0 AND remaining_minutes >= 0 AND logged_minutes >= 0 AND capacity_minutes >= 0)
);

CREATE TABLE work.retrospectives (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   sprint_id uuid NOT NULL UNIQUE,
   state text NOT NULL,
   entries jsonb NOT NULL DEFAULT '[]'::jsonb,
   published_at timestamptz
);

CREATE TABLE integration.connections (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   provider text NOT NULL CHECK (provider IN ('github','jira','ado')),
   account_key text NOT NULL,
   secret_ref text NOT NULL,
   state text NOT NULL,
   sync_config jsonb NOT NULL DEFAULT '{}'::jsonb,
   last_success_at timestamptz,
   UNIQUE (provider,account_key)
);

CREATE TABLE integration.external_identities (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   connection_id uuid NOT NULL,
   external_account_id text NOT NULL,
   login text NOT NULL,
   user_id uuid,
   verified_by uuid,
   verified_at timestamptz,
   UNIQUE (connection_id,external_account_id)
);

CREATE TABLE integration.external_records (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   connection_id uuid NOT NULL,
   kind text NOT NULL CHECK (kind IN ('repository','project','issue','comment','pr','commit','pr_review','check_run')),
   external_id text NOT NULL,
   parent_id uuid,
   project_id uuid,
   item_id uuid,
   comment_id uuid,
   author_identity_id uuid,
   title text,
   state text,
   occurred_at timestamptz,
   provider_updated_at timestamptz,
   synced_at timestamptz NOT NULL,
   cursor text,
   data jsonb NOT NULL DEFAULT '{}'::jsonb,
   agreed_data jsonb NOT NULL DEFAULT '{}'::jsonb,
   raw_payload_key text,
   raw_payload_version text,
   UNIQUE (connection_id,kind,external_id)
);

CREATE TABLE integration.external_links (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   kind text NOT NULL CHECK (kind IN ('pr_commit','pr_issue','project_repository','project_provider')),
   source_id uuid NOT NULL,
   target_id uuid,
   project_id uuid,
   details jsonb NOT NULL DEFAULT '{}'::jsonb,
   CHECK (num_nonnulls(target_id, project_id) = 1)
);

CREATE TABLE review.review_templates (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   template_key uuid NOT NULL,
   revision integer NOT NULL,
   name text NOT NULL,
   state text NOT NULL,
   applicability jsonb NOT NULL DEFAULT '{}'::jsonb,
   definition jsonb NOT NULL DEFAULT '{}'::jsonb,
   published_at timestamptz,
   UNIQUE (template_key,revision)
);

CREATE TABLE review.review_cycles (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   kind text NOT NULL CHECK (kind IN ('monthly','semiannual')),
   name text NOT NULL,
   period_start date NOT NULL,
   period_end date NOT NULL,
   deadline timestamptz NOT NULL,
   template_id uuid NOT NULL,
   state text NOT NULL,
   created_by uuid NOT NULL,
   CHECK (period_end >= period_start)
);

CREATE TABLE review.reviews (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   cycle_id uuid NOT NULL,
   employee_id uuid NOT NULL,
   admin_id uuid NOT NULL,
   state text NOT NULL,
   draft_results jsonb NOT NULL DEFAULT '{}'::jsonb,
   publication_id uuid,
   UNIQUE (cycle_id,employee_id)
);

CREATE TABLE review.review_submissions (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   review_id uuid NOT NULL,
   kind text NOT NULL CHECK (kind IN ('feedback','self','formal','publication','ack','recipient','evidence_link','goal_link')),
   parent_id uuid,
   project_id uuid,
   author_id uuid,
   assignee_id uuid,
   recipient_id uuid,
   evidence_id uuid,
   goal_id uuid,
   period_start date,
   period_end date,
   deadline timestamptz,
   submitted_at timestamptz,
   state text NOT NULL,
   revision integer NOT NULL,
   answers jsonb NOT NULL DEFAULT '{}'::jsonb,
   scores jsonb NOT NULL DEFAULT '{}'::jsonb,
   rationale text,
   access_scope jsonb NOT NULL DEFAULT '{}'::jsonb,
   CHECK (kind NOT IN ('ack','recipient','evidence_link','goal_link') OR parent_id IS NOT NULL),
   CHECK (kind <> 'recipient' OR recipient_id IS NOT NULL),
   CHECK (kind <> 'evidence_link' OR evidence_id IS NOT NULL),
   CHECK (kind <> 'goal_link' OR goal_id IS NOT NULL)
);

CREATE TABLE review.goals (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   employee_id uuid NOT NULL,
   objective text NOT NULL,
   target jsonb NOT NULL DEFAULT '{}'::jsonb,
   due_date date,
   state text NOT NULL,
   progress numeric(12,4),
   details jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE intelligence.evidence (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   evidence_key uuid NOT NULL,
   revision integer NOT NULL,
   employee_id uuid NOT NULL,
   project_id uuid,
   sprint_id uuid,
   department_id uuid,
   manager_id uuid,
   assigner_id uuid,
   source_kind text NOT NULL,
   source_id uuid NOT NULL,
   source_revision integer NOT NULL,
   occurred_at timestamptz NOT NULL,
   visibility text NOT NULL,
   content jsonb NOT NULL DEFAULT '{}'::jsonb,
   UNIQUE (evidence_key,revision)
);

CREATE TABLE intelligence.ai_outputs (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   kind text NOT NULL CHECK (kind IN ('ticket_summary','daily_summary','employee_sprint_summary','sprint_summary','risk','review_suggestion','generation')),
   employee_id uuid,
   project_id uuid,
   sprint_id uuid,
   item_id uuid,
   review_id uuid,
   business_date date,
   model text NOT NULL,
   prompt_version text NOT NULL,
   state text NOT NULL,
   content jsonb NOT NULL DEFAULT '{}'::jsonb,
   citations jsonb NOT NULL DEFAULT '[]'::jsonb,
   feedback jsonb NOT NULL DEFAULT '{}'::jsonb,
   input_hash text NOT NULL,
   generated_at timestamptz
);

CREATE TABLE intelligence.embeddings (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   evidence_id uuid,
   output_id uuid,
   chunk_no integer NOT NULL,
   chunk_text text NOT NULL,
   embedding vector(1536) NOT NULL,
   model text NOT NULL,
   source_revision integer NOT NULL,
   content_hash text NOT NULL,
   CHECK (num_nonnulls(evidence_id, output_id) = 1),
   CHECK (chunk_no >= 0)
);

CREATE TABLE intelligence.conversations (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   owner_id uuid NOT NULL,
   title text NOT NULL,
   project_id uuid,
   scope jsonb NOT NULL DEFAULT '{}'::jsonb,
   archived_at timestamptz
);

CREATE TABLE intelligence.messages (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   conversation_id uuid NOT NULL,
   role text NOT NULL CHECK (role IN ('user','assistant','system')),
   content text NOT NULL,
   citations jsonb NOT NULL DEFAULT '[]'::jsonb,
   feedback jsonb NOT NULL DEFAULT '{}'::jsonb,
   model text,
   metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
   sequence integer NOT NULL,
   UNIQUE (conversation_id,sequence)
);

CREATE TABLE ops.settings (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   kind text NOT NULL CHECK (kind IN ('company','calendar','category','report_policy','notification_policy','preference')),
   setting_key text NOT NULL,
   revision integer NOT NULL,
   state text NOT NULL,
   config jsonb NOT NULL DEFAULT '{}'::jsonb,
   owner_id uuid,
   UNIQUE (kind,setting_key,revision)
);

CREATE TABLE ops.history (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   entity_kind text NOT NULL,
   entity_id uuid NOT NULL,
   entity_revision integer NOT NULL,
   event_type text NOT NULL,
   actor_id uuid,
   occurred_at timestamptz NOT NULL,
   reason text,
   before_data jsonb NOT NULL DEFAULT '{}'::jsonb,
   after_data jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE ops.jobs (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   kind text NOT NULL CHECK (kind IN ('webhook','outbound','conflict','scheduled','outbox','receipt','ai','delivery','attempt')),
   parent_id uuid,
   connection_id uuid,
   notification_id uuid,
   report_id uuid,
   dedupe_key text NOT NULL UNIQUE,
   state text NOT NULL,
   payload jsonb NOT NULL DEFAULT '{}'::jsonb,
   attempts integer NOT NULL DEFAULT 0,
   max_attempts integer NOT NULL,
   next_run_at timestamptz NOT NULL,
   lease_until timestamptz,
   lease_token uuid,
   last_error text,
   completed_at timestamptz,
   CHECK (attempts >= 0 AND max_attempts > 0)
);

CREATE TABLE ops.reports (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   policy_id uuid NOT NULL,
   period_start date NOT NULL,
   period_end date NOT NULL,
   revision integer NOT NULL,
   state text NOT NULL,
   content jsonb NOT NULL DEFAULT '{}'::jsonb,
   source_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
   recipients jsonb NOT NULL DEFAULT '[]'::jsonb,
   attachment_id uuid,
   generated_at timestamptz,
   UNIQUE (policy_id,period_start,period_end,revision),
   CHECK (period_end >= period_start)
);

CREATE TABLE ops.notifications (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   recipient_id uuid NOT NULL,
   policy_id uuid,
   channel text NOT NULL,
   state text NOT NULL,
   subject text NOT NULL,
   content text NOT NULL,
   scheduled_at timestamptz NOT NULL,
   sent_at timestamptz,
   read_at timestamptz,
   dedupe_key text NOT NULL UNIQUE
);

CREATE TABLE ops.attachments (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0),
   owner_id uuid NOT NULL,
   source_kind text NOT NULL,
   source_id uuid NOT NULL,
   bucket text NOT NULL,
   object_key text NOT NULL,
   object_version text,
   filename text NOT NULL,
   mime_type text NOT NULL,
   size_bytes bigint NOT NULL,
   checksum text NOT NULL,
   scan_state text NOT NULL,
   access_scope jsonb NOT NULL DEFAULT '{}'::jsonb,
   UNIQUE (bucket,object_key),
   CHECK (size_bytes >= 0)
);

ALTER TABLE people.users ADD FOREIGN KEY (designation_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX users_email_uq ON people.users (lower(email));

ALTER TABLE people.org_units ADD FOREIGN KEY (parent_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;

ALTER TABLE people.memberships ADD FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE people.memberships ADD FOREIGN KEY (unit_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;

ALTER TABLE people.memberships ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE people.memberships ADD FOREIGN KEY (actor_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE people.memberships ADD CONSTRAINT membership_overlap EXCLUDE USING gist (user_id WITH =, (coalesce(unit_id,project_id)) WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&);

ALTER TABLE people.memberships ADD CONSTRAINT manager_overlap EXCLUDE USING gist (project_id WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&) WHERE (role = 'manager' AND project_id IS NOT NULL);

ALTER TABLE people.memberships ADD CONSTRAINT lead_overlap EXCLUDE USING gist (unit_id WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&) WHERE (role = 'lead' AND unit_id IS NOT NULL);

ALTER TABLE people.projects ADD FOREIGN KEY (department_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;

ALTER TABLE people.projects ADD FOREIGN KEY (calendar_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;

ALTER TABLE people.handovers ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE people.handovers ADD FOREIGN KEY (unit_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;

ALTER TABLE people.handovers ADD FOREIGN KEY (outgoing_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE people.handovers ADD FOREIGN KEY (incoming_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE people.handovers ADD FOREIGN KEY (requested_by) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE people.handover_requirements ADD FOREIGN KEY (handover_id) REFERENCES people.handovers(id) ON DELETE RESTRICT;

ALTER TABLE people.handover_requirements ADD FOREIGN KEY (submission_id) REFERENCES review.review_submissions(id) ON DELETE RESTRICT;

ALTER TABLE people.auth_tokens ADD FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE people.auth_tokens ADD FOREIGN KEY (invited_by) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE work.work_items ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE work.work_items ADD FOREIGN KEY (category_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;

ALTER TABLE work.work_items ADD FOREIGN KEY (creator_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE work.work_items ADD FOREIGN KEY (retro_id) REFERENCES work.retrospectives(id) ON DELETE RESTRICT;

CREATE INDEX items_project_status ON work.work_items(project_id,status);

ALTER TABLE work.work_assignments ADD FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

ALTER TABLE work.work_assignments ADD FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE work.work_assignments ADD FOREIGN KEY (assigned_by) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE work.work_assignments ADD CONSTRAINT assignment_overlap EXCLUDE USING gist (item_id WITH =, user_id WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&);

ALTER TABLE work.work_links ADD FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

ALTER TABLE work.work_links ADD FOREIGN KEY (related_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

ALTER TABLE work.work_comments ADD FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

ALTER TABLE work.work_comments ADD FOREIGN KEY (author_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE work.work_comments ADD FOREIGN KEY (external_author_id) REFERENCES integration.external_identities(id) ON DELETE RESTRICT;

ALTER TABLE work.sprints ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX one_active_sprint ON work.sprints(project_id) WHERE state = 'active';

ALTER TABLE work.sprint_items ADD FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;

ALTER TABLE work.sprint_items ADD FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX open_sprint_item ON work.sprint_items(sprint_id,item_id) WHERE removed_at IS NULL;

ALTER TABLE work.work_entries ADD FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE work.work_entries ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE work.work_entries ADD FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;

ALTER TABLE work.work_entries ADD FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

ALTER TABLE work.work_entries ADD FOREIGN KEY (approved_by) REFERENCES people.users(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX checkin_uq ON work.work_entries(user_id,project_id,business_date) WHERE kind = 'checkin';

ALTER TABLE work.sprint_snapshots ADD FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;

ALTER TABLE work.sprint_snapshots ADD FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE work.retrospectives ADD FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_identities ADD FOREIGN KEY (connection_id) REFERENCES integration.connections(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_identities ADD FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_identities ADD FOREIGN KEY (verified_by) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_records ADD FOREIGN KEY (connection_id) REFERENCES integration.connections(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_records ADD FOREIGN KEY (parent_id) REFERENCES integration.external_records(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_records ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_records ADD FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_records ADD FOREIGN KEY (comment_id) REFERENCES work.work_comments(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_records ADD FOREIGN KEY (author_identity_id) REFERENCES integration.external_identities(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_links ADD FOREIGN KEY (source_id) REFERENCES integration.external_records(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_links ADD FOREIGN KEY (target_id) REFERENCES integration.external_records(id) ON DELETE RESTRICT;

ALTER TABLE integration.external_links ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX external_link_uq ON integration.external_links(kind,source_id,target_id,project_id) NULLS NOT DISTINCT;

CREATE UNIQUE INDEX repository_owner_uq ON integration.external_links(source_id) WHERE kind = 'project_repository';

ALTER TABLE review.review_cycles ADD FOREIGN KEY (template_id) REFERENCES review.review_templates(id) ON DELETE RESTRICT;

ALTER TABLE review.review_cycles ADD FOREIGN KEY (created_by) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE review.reviews ADD FOREIGN KEY (cycle_id) REFERENCES review.review_cycles(id) ON DELETE RESTRICT;

ALTER TABLE review.reviews ADD FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE review.reviews ADD FOREIGN KEY (admin_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE review.reviews ADD FOREIGN KEY (publication_id) REFERENCES review.review_submissions(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (review_id) REFERENCES review.reviews(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (parent_id) REFERENCES review.review_submissions(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (author_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (assignee_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (recipient_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (evidence_id) REFERENCES intelligence.evidence(id) ON DELETE RESTRICT;

ALTER TABLE review.review_submissions ADD FOREIGN KEY (goal_id) REFERENCES review.goals(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX publication_revision_uq ON review.review_submissions(review_id,revision) WHERE kind = 'publication';

ALTER TABLE review.goals ADD FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.evidence ADD FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.evidence ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.evidence ADD FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.evidence ADD FOREIGN KEY (department_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.evidence ADD FOREIGN KEY (manager_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.evidence ADD FOREIGN KEY (assigner_id) REFERENCES people.users(id) ON DELETE RESTRICT;

CREATE INDEX evidence_employee_date ON intelligence.evidence(employee_id,occurred_at);

ALTER TABLE intelligence.ai_outputs ADD FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.ai_outputs ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.ai_outputs ADD FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.ai_outputs ADD FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.ai_outputs ADD FOREIGN KEY (review_id) REFERENCES review.reviews(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.embeddings ADD FOREIGN KEY (evidence_id) REFERENCES intelligence.evidence(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.embeddings ADD FOREIGN KEY (output_id) REFERENCES intelligence.ai_outputs(id) ON DELETE RESTRICT;

CREATE UNIQUE INDEX embedding_chunk_uq ON intelligence.embeddings(evidence_id,output_id,model,source_revision,chunk_no) NULLS NOT DISTINCT;

CREATE INDEX embedding_hnsw ON intelligence.embeddings USING hnsw (embedding vector_cosine_ops);

ALTER TABLE intelligence.conversations ADD FOREIGN KEY (owner_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.conversations ADD FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;

ALTER TABLE intelligence.messages ADD FOREIGN KEY (conversation_id) REFERENCES intelligence.conversations(id) ON DELETE RESTRICT;

ALTER TABLE ops.settings ADD FOREIGN KEY (owner_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE ops.history ADD FOREIGN KEY (actor_id) REFERENCES people.users(id) ON DELETE RESTRICT;

CREATE INDEX history_entity ON ops.history(entity_kind,entity_id,occurred_at);

ALTER TABLE ops.jobs ADD FOREIGN KEY (parent_id) REFERENCES ops.jobs(id) ON DELETE RESTRICT;

ALTER TABLE ops.jobs ADD FOREIGN KEY (connection_id) REFERENCES integration.connections(id) ON DELETE RESTRICT;

ALTER TABLE ops.jobs ADD FOREIGN KEY (notification_id) REFERENCES ops.notifications(id) ON DELETE RESTRICT;

ALTER TABLE ops.jobs ADD FOREIGN KEY (report_id) REFERENCES ops.reports(id) ON DELETE RESTRICT;

CREATE INDEX jobs_due ON ops.jobs(next_run_at) WHERE state = 'pending';

ALTER TABLE ops.reports ADD FOREIGN KEY (policy_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;

ALTER TABLE ops.reports ADD FOREIGN KEY (attachment_id) REFERENCES ops.attachments(id) ON DELETE RESTRICT;

ALTER TABLE ops.notifications ADD FOREIGN KEY (recipient_id) REFERENCES people.users(id) ON DELETE RESTRICT;

ALTER TABLE ops.notifications ADD FOREIGN KEY (policy_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;

ALTER TABLE ops.attachments ADD FOREIGN KEY (owner_id) REFERENCES people.users(id) ON DELETE RESTRICT;

CREATE TABLE people.roles (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   code text NOT NULL UNIQUE CHECK (code ~ '^[A-Z][A-Z0-9_]*$'),
   name text NOT NULL,
   description text,
   is_system boolean NOT NULL DEFAULT false,
   is_active boolean NOT NULL DEFAULT true,
   created_at timestamptz NOT NULL DEFAULT now(),
   updated_at timestamptz NOT NULL DEFAULT now(),
   version integer NOT NULL DEFAULT 1 CHECK (version > 0)
);
CREATE TABLE people.permissions (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   code text NOT NULL UNIQUE CHECK (code ~ '^[a-z][a-z0-9_.]*$'),
   description text NOT NULL,
   created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE people.user_roles (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   user_id uuid NOT NULL REFERENCES people.users(id),
   role_id uuid NOT NULL REFERENCES people.roles(id),
   assigned_by uuid REFERENCES people.users(id),
   valid_from timestamptz NOT NULL DEFAULT now(),
   valid_to timestamptz,
   created_at timestamptz NOT NULL DEFAULT now(),
   CHECK (valid_to IS NULL OR valid_to > valid_from),
   EXCLUDE USING gist (user_id WITH =, role_id WITH =,
       tstzrange(valid_from,valid_to,'[)') WITH &&)
);
CREATE INDEX user_roles_role_idx ON people.user_roles(role_id,user_id);
CREATE TABLE people.role_permissions (
   id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
   role_id uuid NOT NULL REFERENCES people.roles(id),
   permission_id uuid NOT NULL REFERENCES people.permissions(id),
   granted_by uuid REFERENCES people.users(id),
   created_at timestamptz NOT NULL DEFAULT now(),
   UNIQUE (role_id,permission_id)
);
CREATE INDEX role_permissions_permission_idx ON people.role_permissions(permission_id);

INSERT INTO people.roles(code,name,is_system) VALUES
('ADMIN','Admin',true),('MANAGER','Manager',true),('EMPLOYEE','Employee',true);
INSERT INTO people.permissions(code,description) VALUES
('ai.read','Ai read'),
('ai.write','Ai write'),
('audit.read','Audit read'),
('handover.emergency','Handover emergency'),
('integration.manage','Integration manage'),
('org.manage','Org manage'),
('project.manage','Project manage'),
('rbac.manage','Rbac manage'),
('report.read','Report read'),
('review.feedback','Review feedback'),
('review.formal','Review formal'),
('review.publish','Review publish'),
('review.read','Review read'),
('review.self','Review self'),
('work.approve','Work approve'),
('work.read','Work read'),
('work.write','Work write');
INSERT INTO people.role_permissions(role_id,permission_id)
SELECT r.id,p.id FROM (VALUES
('ADMIN','rbac.manage'),
('ADMIN','org.manage'),
('ADMIN','project.manage'),
('ADMIN','work.read'),
('ADMIN','work.write'),
('ADMIN','work.approve'),
('ADMIN','review.feedback'),
('ADMIN','review.formal'),
('ADMIN','review.publish'),
('ADMIN','review.read'),
('ADMIN','handover.emergency'),
('ADMIN','integration.manage'),
('ADMIN','report.read'),
('ADMIN','ai.read'),
('ADMIN','ai.write'),
('ADMIN','audit.read'),
('MANAGER','project.manage'),
('MANAGER','work.read'),
('MANAGER','work.write'),
('MANAGER','work.approve'),
('MANAGER','review.feedback'),
('MANAGER','review.read'),
('MANAGER','report.read'),
('MANAGER','ai.read'),
('MANAGER','ai.write'),
('EMPLOYEE','work.read'),
('EMPLOYEE','work.write'),
('EMPLOYEE','review.read'),
('EMPLOYEE','review.self'),
('EMPLOYEE','report.read'),
('EMPLOYEE','ai.read'),
('EMPLOYEE','ai.write')
) AS v(role_code,permission_code)
JOIN people.roles r ON r.code=v.role_code
JOIN people.permissions p ON p.code=v.permission_code;
CREATE FUNCTION people.has_role(uid uuid, role_code text, at_time timestamptz)
RETURNS boolean LANGUAGE sql STABLE AS $$
SELECT EXISTS (SELECT 1 FROM people.user_roles ur
JOIN people.roles r ON r.id=ur.role_id
WHERE ur.user_id=uid AND r.code=role_code AND r.is_active
AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> at_time);
$$;
CREATE FUNCTION people.has_permission(uid uuid, permission_code text)
RETURNS boolean LANGUAGE sql STABLE AS $$
SELECT EXISTS (SELECT 1 FROM people.user_roles ur
JOIN people.roles r ON r.id=ur.role_id
JOIN people.role_permissions rp ON rp.role_id=r.id
JOIN people.permissions p ON p.id=rp.permission_id
WHERE ur.user_id=uid AND r.is_active AND p.code=permission_code
AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> transaction_timestamp());
$$;
CREATE FUNCTION people.role_covers(uid uuid, role_code text, span tstzrange)
RETURNS boolean LANGUAGE sql STABLE AS $$
SELECT EXISTS (SELECT 1 FROM people.user_roles ur
JOIN people.roles r ON r.id=ur.role_id
WHERE ur.user_id=uid AND r.code=role_code AND r.is_active
AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> span);
$$;
CREATE FUNCTION people.protect_system_role() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
IF OLD.is_system THEN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'System role cannot be deleted'; END IF;
 IF NEW.code<>OLD.code OR NOT NEW.is_system OR NOT NEW.is_active THEN
  RAISE EXCEPTION 'System role identity is protected';
 END IF;
END IF;
IF TG_OP='DELETE' THEN RETURN OLD; END IF;
RETURN NEW;
END $$;
CREATE TRIGGER protect_system_role BEFORE UPDATE OR DELETE ON people.roles
FOR EACH ROW EXECUTE FUNCTION people.protect_system_role();

-- Review hardening: apply after all tables and baseline foreign keys.
ALTER TABLE people.org_units ADD UNIQUE (id,kind);
ALTER TABLE people.memberships ADD COLUMN unit_kind text;
ALTER TABLE people.memberships ADD COLUMN emergency_handover_id uuid REFERENCES people.handovers(id);
ALTER TABLE people.handovers ADD COLUMN is_emergency boolean NOT NULL DEFAULT false;
ALTER TABLE people.memberships ADD CHECK ((unit_id IS NULL) = (unit_kind IS NULL));
ALTER TABLE people.memberships ADD FOREIGN KEY (unit_id,unit_kind) REFERENCES people.org_units(id,kind);
ALTER TABLE people.memberships ADD CONSTRAINT one_department_at_a_time EXCLUDE USING gist
(user_id WITH =, tstzrange(valid_from,valid_to,'[)') WITH &&) WHERE (unit_kind='department');
ALTER TABLE people.projects ADD COLUMN department_kind text GENERATED ALWAYS AS ('department'::text) STORED;
ALTER TABLE people.projects ADD FOREIGN KEY (department_id,department_kind) REFERENCES people.org_units(id,kind);
ALTER TABLE people.memberships ADD CHECK (role <> 'manager' OR project_id IS NOT NULL);
ALTER TABLE people.memberships ADD CHECK (role <> 'lead' OR (unit_kind IS NOT NULL AND unit_kind='department'));
ALTER TABLE people.memberships ADD CHECK (emergency_handover_id IS NULL OR role IN ('manager','lead'));
-- Deferred final-state guard: history is preserved; current/future assignments
-- must satisfy current role and continuous department coverage.
CREATE FUNCTION people.validate_responsibility() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
IF EXISTS (
 SELECT 1 FROM people.memberships m JOIN people.users u ON u.id=m.user_id
 LEFT JOIN people.projects p ON p.id=m.project_id
 WHERE (m.valid_to IS NULL OR m.valid_to>transaction_timestamp())
   AND (m.project_id IS NOT NULL OR m.role='lead')
   AND NOT (
     (m.emergency_handover_id IS NULL AND
      (m.role NOT IN ('manager','lead') OR people.role_covers(u.id,'MANAGER',tstzrange(greatest(m.valid_from,transaction_timestamp()),m.valid_to,'[)')) AND NOT EXISTS (SELECT 1 FROM people.user_roles ar
       JOIN people.roles rr ON rr.id=ar.role_id
       WHERE ar.user_id=u.id AND rr.code='ADMIN' AND rr.is_active
         AND tstzrange(ar.valid_from,ar.valid_to,'[)') &&
             tstzrange(greatest(m.valid_from,transaction_timestamp()),m.valid_to,'[)'))) AND
      EXISTS (SELECT 1 FROM people.memberships d
       WHERE d.user_id=m.user_id AND d.unit_kind='department'
         AND d.unit_id=coalesce(p.department_id,m.unit_id)
         AND tstzrange(d.valid_from,d.valid_to,'[)') @>
             tstzrange(greatest(m.valid_from,transaction_timestamp()),m.valid_to,'[)')))
     OR (people.role_covers(u.id,'ADMIN',tstzrange(greatest(m.valid_from,transaction_timestamp()),m.valid_to,'[)')) AND m.role IN ('manager','lead') AND EXISTS (
      SELECT 1 FROM people.handovers h JOIN people.users a ON a.id=h.requested_by
      WHERE h.id=m.emergency_handover_id AND h.is_emergency AND h.state='completed'
        AND people.has_role(a.id,'ADMIN',h.effective_at) AND h.incoming_id=m.user_id
        AND h.project_id IS NOT DISTINCT FROM m.project_id
        AND h.unit_id IS NOT DISTINCT FROM m.unit_id
        AND h.effective_at=m.valid_from AND nullif(btrim(h.reason),'') IS NOT NULL))
   )
) THEN RAISE EXCEPTION 'Invalid project membership or responsibility eligibility' USING ERRCODE='23514'; END IF;
RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER membership_eligibility AFTER INSERT OR UPDATE OR DELETE ON people.memberships
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION people.validate_responsibility();
CREATE CONSTRAINT TRIGGER user_eligibility AFTER UPDATE ON people.users
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION people.validate_responsibility();
CREATE CONSTRAINT TRIGGER project_eligibility AFTER UPDATE ON people.projects
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION people.validate_responsibility();
CREATE CONSTRAINT TRIGGER handover_eligibility AFTER UPDATE OR DELETE ON people.handovers
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION people.validate_responsibility();
CREATE CONSTRAINT TRIGGER user_role_eligibility AFTER INSERT OR UPDATE OR DELETE ON people.user_roles
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION people.validate_responsibility();
CREATE CONSTRAINT TRIGGER role_eligibility AFTER UPDATE OR DELETE ON people.roles
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION people.validate_responsibility();
ALTER TABLE work.work_items ADD UNIQUE (id,project_id);
ALTER TABLE work.sprints ADD UNIQUE (id,project_id);
ALTER TABLE work.sprint_items ADD COLUMN project_id uuid NOT NULL;
ALTER TABLE work.sprint_items ADD FOREIGN KEY (sprint_id,project_id) REFERENCES work.sprints(id,project_id);
ALTER TABLE work.sprint_items ADD FOREIGN KEY (item_id,project_id) REFERENCES work.work_items(id,project_id);
ALTER TABLE work.work_entries ADD CHECK ((sprint_id IS NULL AND item_id IS NULL) OR project_id IS NOT NULL);
ALTER TABLE work.work_entries ADD FOREIGN KEY (sprint_id,project_id) REFERENCES work.sprints(id,project_id);
ALTER TABLE work.work_entries ADD FOREIGN KEY (item_id,project_id) REFERENCES work.work_items(id,project_id);
ALTER TABLE work.work_entries ADD CHECK (approved_by IS NULL OR approved_by<>user_id);
ALTER TABLE review.review_submissions ADD UNIQUE (id,review_id);
ALTER TABLE review.review_submissions ADD UNIQUE (id,review_id,kind,state);
ALTER TABLE review.review_submissions ADD CHECK (kind<>'publication' OR (state='published' AND revision>0 AND submitted_at IS NOT NULL));
ALTER TABLE review.reviews ADD COLUMN publication_kind text GENERATED ALWAYS AS ('publication'::text) STORED;
ALTER TABLE review.reviews ADD COLUMN publication_state text GENERATED ALWAYS AS ('published'::text) STORED;
ALTER TABLE review.reviews ADD FOREIGN KEY (publication_id,id,publication_kind,publication_state)
REFERENCES review.review_submissions(id,review_id,kind,state);
ALTER TABLE review.review_submissions ADD FOREIGN KEY (parent_id,review_id) REFERENCES review.review_submissions(id,review_id);
CREATE FUNCTION review.freeze_publication() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
IF OLD.kind='publication' THEN RAISE EXCEPTION 'Publication is immutable; insert a new revision' USING ERRCODE='23514'; END IF;
IF TG_OP='DELETE' THEN RETURN OLD; END IF;
IF NEW.kind='publication' THEN RAISE EXCEPTION 'Insert a separate publication row' USING ERRCODE='23514'; END IF;
RETURN NEW;
END $$;
CREATE TRIGGER freeze_publication BEFORE UPDATE OR DELETE ON review.review_submissions
FOR EACH ROW EXECUTE FUNCTION review.freeze_publication();
CREATE INDEX jobs_expired_lease ON ops.jobs(lease_until) WHERE state='running';
CREATE FUNCTION review.advance_publication() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE previous_revision integer; next_revision integer;
BEGIN
IF OLD.publication_id IS NOT NULL AND NEW.publication_id IS DISTINCT FROM OLD.publication_id THEN
 IF NEW.publication_id IS NULL THEN RAISE EXCEPTION 'Cannot clear published review'; END IF;
 SELECT revision INTO previous_revision FROM review.review_submissions WHERE id=OLD.publication_id;
 SELECT revision INTO next_revision FROM review.review_submissions WHERE id=NEW.publication_id;
 IF next_revision IS NULL OR next_revision<=previous_revision THEN RAISE EXCEPTION 'Publication revision must increase'; END IF;
END IF;
RETURN NEW;
END $$;
CREATE TRIGGER advance_publication BEFORE UPDATE ON review.reviews FOR EACH ROW EXECUTE FUNCTION review.advance_publication();
