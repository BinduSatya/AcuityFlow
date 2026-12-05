--
-- PostgreSQL database dump
--

\restrict lSLJXN78N4McjxTphbWxODoIkSNOLzwIDMxkcWGOOB9b65ByVHtCsOB5xtHYpwN

-- Dumped from database version 16.16 (Debian 16.16-1.pgdg12+1)
-- Dumped by pg_dump version 16.16 (Debian 16.16-1.pgdg12+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: integration; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA integration;


--
-- Name: intelligence; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA intelligence;


--
-- Name: ops; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA ops;


--
-- Name: people; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA people;


--
-- Name: review; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA review;


--
-- Name: work; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA work;


--
-- Name: btree_gist; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public;


--
-- Name: EXTENSION btree_gist; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION btree_gist IS 'support for indexing common datatypes in GiST';


--
-- Name: pgcrypto; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;


--
-- Name: EXTENSION pgcrypto; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION pgcrypto IS 'cryptographic functions';


--
-- Name: vector; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;


--
-- Name: EXTENSION vector; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';


--
-- Name: has_permission(uuid, text); Type: FUNCTION; Schema: people; Owner: -
--

CREATE FUNCTION people.has_permission(uid uuid, permission_code text) RETURNS boolean
    LANGUAGE sql STABLE
    AS $$ SELECT EXISTS (SELECT 1 FROM people.user_roles ur JOIN people.roles r ON r.id=ur.role_id JOIN people.role_permissions rp ON rp.role_id=r.id JOIN people.permissions p ON p.id=rp.permission_id WHERE ur.user_id=uid AND r.is_active AND p.code=permission_code AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> transaction_timestamp());$$;


--
-- Name: has_role(uuid, text, timestamp with time zone); Type: FUNCTION; Schema: people; Owner: -
--

CREATE FUNCTION people.has_role(uid uuid, role_code text, at_time timestamp with time zone) RETURNS boolean
    LANGUAGE sql STABLE
    AS $$ SELECT EXISTS (SELECT 1 FROM people.user_roles ur JOIN people.roles r ON r.id=ur.role_id WHERE ur.user_id=uid AND r.code=role_code AND r.is_active AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> at_time);$$;


--
-- Name: protect_system_role(); Type: FUNCTION; Schema: people; Owner: -
--

CREATE FUNCTION people.protect_system_role() RETURNS trigger
    LANGUAGE plpgsql
    AS $$BEGIN IF OLD.is_system THEN  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'System role cannot be deleted'; END IF;  IF NEW.code<>OLD.code OR NOT NEW.is_system OR NOT NEW.is_active THEN   RAISE EXCEPTION 'System role identity is protected';  END IF; END IF; IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;END $$;


--
-- Name: role_covers(uuid, text, tstzrange); Type: FUNCTION; Schema: people; Owner: -
--

CREATE FUNCTION people.role_covers(uid uuid, role_code text, span tstzrange) RETURNS boolean
    LANGUAGE sql STABLE
    AS $$ SELECT EXISTS (SELECT 1 FROM people.user_roles ur JOIN people.roles r ON r.id=ur.role_id WHERE ur.user_id=uid AND r.code=role_code AND r.is_active AND tstzrange(ur.valid_from,ur.valid_to,'[)') @> span);$$;


--
-- Name: advance_publication(); Type: FUNCTION; Schema: review; Owner: -
--

CREATE FUNCTION review.advance_publication() RETURNS trigger
    LANGUAGE plpgsql
    AS $$DECLARE previous_revision integer; next_revision integer;BEGIN IF OLD.publication_id IS NOT NULL AND NEW.publication_id IS DISTINCT FROM OLD.publication_id THEN  IF NEW.publication_id IS NULL THEN RAISE EXCEPTION 'Cannot clear published review'; END IF;  SELECT revision INTO previous_revision FROM review.review_submissions WHERE id=OLD.publication_id;  SELECT revision INTO next_revision FROM review.review_submissions WHERE id=NEW.publication_id;  IF next_revision IS NULL OR next_revision<=previous_revision THEN RAISE EXCEPTION 'Publication revision must increase'; END IF; END IF; RETURN NEW;END $$;


--
-- Name: freeze_publication(); Type: FUNCTION; Schema: review; Owner: -
--

CREATE FUNCTION review.freeze_publication() RETURNS trigger
    LANGUAGE plpgsql
    AS $$BEGIN IF OLD.kind='publication' THEN RAISE EXCEPTION 'Publication is immutable; insert a new revision' USING ERRCODE='23514'; END IF; IF TG_OP='DELETE' THEN RETURN OLD; END IF; IF NEW.kind='publication' THEN RAISE EXCEPTION 'Insert a separate publication row' USING ERRCODE='23514'; END IF; RETURN NEW;END $$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: connections; Type: TABLE; Schema: integration; Owner: -
--

CREATE TABLE integration.connections (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    provider text NOT NULL,
    account_key text NOT NULL,
    secret_ref text NOT NULL,
    state text NOT NULL,
    sync_config jsonb DEFAULT '{}'::jsonb NOT NULL,
    last_success_at timestamp with time zone,
    CONSTRAINT connections_provider_check CHECK ((provider = ANY (ARRAY['github'::text, 'jira'::text, 'ado'::text]))),
    CONSTRAINT connections_version_check CHECK ((version > 0))
);


--
-- Name: external_identities; Type: TABLE; Schema: integration; Owner: -
--

CREATE TABLE integration.external_identities (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    connection_id uuid NOT NULL,
    external_account_id text NOT NULL,
    login text NOT NULL,
    user_id uuid,
    verified_by uuid,
    verified_at timestamp with time zone,
    CONSTRAINT external_identities_version_check CHECK ((version > 0))
);


--
-- Name: external_links; Type: TABLE; Schema: integration; Owner: -
--

CREATE TABLE integration.external_links (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    kind text NOT NULL,
    source_id uuid NOT NULL,
    target_id uuid,
    project_id uuid,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT external_links_check CHECK ((num_nonnulls(target_id, project_id) = 1)),
    CONSTRAINT external_links_kind_check CHECK ((kind = ANY (ARRAY['pr_commit'::text, 'pr_issue'::text, 'project_repository'::text, 'project_provider'::text]))),
    CONSTRAINT external_links_version_check CHECK ((version > 0))
);


--
-- Name: external_records; Type: TABLE; Schema: integration; Owner: -
--

CREATE TABLE integration.external_records (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    connection_id uuid NOT NULL,
    kind text NOT NULL,
    external_id text NOT NULL,
    parent_id uuid,
    project_id uuid,
    item_id uuid,
    comment_id uuid,
    author_identity_id uuid,
    title text,
    state text,
    occurred_at timestamp with time zone,
    provider_updated_at timestamp with time zone,
    synced_at timestamp with time zone NOT NULL,
    cursor text,
    data jsonb DEFAULT '{}'::jsonb NOT NULL,
    agreed_data jsonb DEFAULT '{}'::jsonb NOT NULL,
    raw_payload_key text,
    raw_payload_version text,
    CONSTRAINT external_records_kind_check CHECK ((kind = ANY (ARRAY['repository'::text, 'project'::text, 'issue'::text, 'comment'::text, 'pr'::text, 'commit'::text, 'pr_review'::text, 'check_run'::text]))),
    CONSTRAINT external_records_version_check CHECK ((version > 0))
);


--
-- Name: ai_outputs; Type: TABLE; Schema: intelligence; Owner: -
--

CREATE TABLE intelligence.ai_outputs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    kind text NOT NULL,
    employee_id uuid,
    project_id uuid,
    sprint_id uuid,
    item_id uuid,
    review_id uuid,
    business_date date,
    model text NOT NULL,
    prompt_version text NOT NULL,
    state text NOT NULL,
    content jsonb DEFAULT '{}'::jsonb NOT NULL,
    citations jsonb DEFAULT '[]'::jsonb NOT NULL,
    feedback jsonb DEFAULT '{}'::jsonb NOT NULL,
    input_hash text NOT NULL,
    generated_at timestamp with time zone,
    CONSTRAINT ai_outputs_kind_check CHECK ((kind = ANY (ARRAY['ticket_summary'::text, 'daily_summary'::text, 'employee_sprint_summary'::text, 'sprint_summary'::text, 'risk'::text, 'review_suggestion'::text, 'generation'::text]))),
    CONSTRAINT ai_outputs_version_check CHECK ((version > 0))
);


--
-- Name: conversations; Type: TABLE; Schema: intelligence; Owner: -
--

CREATE TABLE intelligence.conversations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    project_id uuid,
    scope jsonb DEFAULT '{}'::jsonb NOT NULL,
    archived_at timestamp with time zone,
    CONSTRAINT conversations_version_check CHECK ((version > 0))
);


--
-- Name: embeddings; Type: TABLE; Schema: intelligence; Owner: -
--

CREATE TABLE intelligence.embeddings (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    evidence_id uuid,
    output_id uuid,
    chunk_no integer NOT NULL,
    chunk_text text NOT NULL,
    embedding public.vector(1536) NOT NULL,
    model text NOT NULL,
    source_revision integer NOT NULL,
    content_hash text NOT NULL,
    CONSTRAINT embeddings_check CHECK ((num_nonnulls(evidence_id, output_id) = 1)),
    CONSTRAINT embeddings_chunk_no_check CHECK ((chunk_no >= 0))
);


--
-- Name: evidence; Type: TABLE; Schema: intelligence; Owner: -
--

CREATE TABLE intelligence.evidence (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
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
    occurred_at timestamp with time zone NOT NULL,
    visibility text NOT NULL,
    content jsonb DEFAULT '{}'::jsonb NOT NULL
);


--
-- Name: messages; Type: TABLE; Schema: intelligence; Owner: -
--

CREATE TABLE intelligence.messages (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    conversation_id uuid NOT NULL,
    role text NOT NULL,
    content text NOT NULL,
    citations jsonb DEFAULT '[]'::jsonb NOT NULL,
    feedback jsonb DEFAULT '{}'::jsonb NOT NULL,
    model text,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    sequence integer NOT NULL,
    CONSTRAINT messages_role_check CHECK ((role = ANY (ARRAY['user'::text, 'assistant'::text, 'system'::text]))),
    CONSTRAINT messages_version_check CHECK ((version > 0))
);


--
-- Name: attachments; Type: TABLE; Schema: ops; Owner: -
--

CREATE TABLE ops.attachments (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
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
    access_scope jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT attachments_size_bytes_check CHECK ((size_bytes >= 0)),
    CONSTRAINT attachments_version_check CHECK ((version > 0))
);


--
-- Name: history; Type: TABLE; Schema: ops; Owner: -
--

CREATE TABLE ops.history (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    entity_kind text NOT NULL,
    entity_id uuid NOT NULL,
    entity_revision integer NOT NULL,
    event_type text NOT NULL,
    actor_id uuid,
    occurred_at timestamp with time zone NOT NULL,
    reason text,
    before_data jsonb DEFAULT '{}'::jsonb NOT NULL,
    after_data jsonb DEFAULT '{}'::jsonb NOT NULL
);


--
-- Name: jobs; Type: TABLE; Schema: ops; Owner: -
--

CREATE TABLE ops.jobs (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    kind text NOT NULL,
    parent_id uuid,
    connection_id uuid,
    notification_id uuid,
    report_id uuid,
    dedupe_key text NOT NULL,
    state text NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    max_attempts integer NOT NULL,
    next_run_at timestamp with time zone NOT NULL,
    lease_until timestamp with time zone,
    lease_token uuid,
    last_error text,
    completed_at timestamp with time zone,
    CONSTRAINT jobs_check CHECK (((attempts >= 0) AND (max_attempts > 0))),
    CONSTRAINT jobs_kind_check CHECK ((kind = ANY (ARRAY['webhook'::text, 'outbound'::text, 'conflict'::text, 'scheduled'::text, 'outbox'::text, 'receipt'::text, 'ai'::text, 'delivery'::text, 'attempt'::text]))),
    CONSTRAINT jobs_version_check CHECK ((version > 0))
);


--
-- Name: notifications; Type: TABLE; Schema: ops; Owner: -
--

CREATE TABLE ops.notifications (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    recipient_id uuid NOT NULL,
    policy_id uuid,
    channel text NOT NULL,
    state text NOT NULL,
    subject text NOT NULL,
    content text NOT NULL,
    scheduled_at timestamp with time zone NOT NULL,
    sent_at timestamp with time zone,
    read_at timestamp with time zone,
    dedupe_key text NOT NULL,
    CONSTRAINT notifications_version_check CHECK ((version > 0))
);


--
-- Name: reports; Type: TABLE; Schema: ops; Owner: -
--

CREATE TABLE ops.reports (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    policy_id uuid NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    revision integer NOT NULL,
    state text NOT NULL,
    content jsonb DEFAULT '{}'::jsonb NOT NULL,
    source_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    recipients jsonb DEFAULT '[]'::jsonb NOT NULL,
    attachment_id uuid,
    generated_at timestamp with time zone,
    CONSTRAINT reports_check CHECK ((period_end >= period_start)),
    CONSTRAINT reports_version_check CHECK ((version > 0))
);


--
-- Name: settings; Type: TABLE; Schema: ops; Owner: -
--

CREATE TABLE ops.settings (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    kind text NOT NULL,
    setting_key text NOT NULL,
    revision integer NOT NULL,
    state text NOT NULL,
    config jsonb DEFAULT '{}'::jsonb NOT NULL,
    owner_id uuid,
    CONSTRAINT settings_kind_check CHECK ((kind = ANY (ARRAY['company'::text, 'calendar'::text, 'category'::text, 'report_policy'::text, 'notification_policy'::text, 'preference'::text]))),
    CONSTRAINT settings_version_check CHECK ((version > 0))
);


--
-- Name: auth_tokens; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.auth_tokens (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    user_id uuid NOT NULL,
    kind text NOT NULL,
    token_hash text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    used_at timestamp with time zone,
    invited_by uuid,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT auth_tokens_kind_check CHECK ((kind = ANY (ARRAY['invite'::text, 'session'::text, 'reset'::text]))),
    CONSTRAINT auth_tokens_version_check CHECK ((version > 0))
);


--
-- Name: handover_requirements; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.handover_requirements (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    handover_id uuid NOT NULL,
    submission_id uuid NOT NULL,
    CONSTRAINT handover_requirements_version_check CHECK ((version > 0))
);


--
-- Name: handovers; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.handovers (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    project_id uuid,
    unit_id uuid,
    outgoing_id uuid NOT NULL,
    incoming_id uuid NOT NULL,
    requested_by uuid NOT NULL,
    accepted_at timestamp with time zone,
    effective_at timestamp with time zone,
    state text NOT NULL,
    reason text,
    is_emergency boolean DEFAULT false NOT NULL,
    CONSTRAINT handovers_check CHECK ((num_nonnulls(project_id, unit_id) = 1)),
    CONSTRAINT handovers_check1 CHECK ((outgoing_id <> incoming_id)),
    CONSTRAINT handovers_version_check CHECK ((version > 0))
);


--
-- Name: memberships; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.memberships (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    user_id uuid NOT NULL,
    unit_id uuid,
    project_id uuid,
    role text NOT NULL,
    valid_from timestamp with time zone NOT NULL,
    valid_to timestamp with time zone,
    actor_id uuid NOT NULL,
    end_reason text,
    unit_kind text,
    emergency_handover_id uuid,
    CONSTRAINT memberships_check CHECK ((num_nonnulls(unit_id, project_id) = 1)),
    CONSTRAINT memberships_check1 CHECK (((valid_to IS NULL) OR (valid_to > valid_from))),
    CONSTRAINT memberships_check2 CHECK (((unit_id IS NULL) = (unit_kind IS NULL))),
    CONSTRAINT memberships_check3 CHECK (((role <> 'manager'::text) OR (project_id IS NOT NULL))),
    CONSTRAINT memberships_check4 CHECK (((role <> 'lead'::text) OR ((unit_kind IS NOT NULL) AND (unit_kind = 'department'::text)))),
    CONSTRAINT memberships_check5 CHECK (((emergency_handover_id IS NULL) OR (role = ANY (ARRAY['manager'::text, 'lead'::text])))),
    CONSTRAINT memberships_role_check CHECK ((role = ANY (ARRAY['member'::text, 'lead'::text, 'manager'::text]))),
    CONSTRAINT memberships_version_check CHECK ((version > 0))
);


--
-- Name: org_units; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.org_units (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    kind text NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    parent_id uuid,
    status text NOT NULL,
    CONSTRAINT org_units_kind_check CHECK ((kind = ANY (ARRAY['department'::text, 'team'::text, 'designation'::text]))),
    CONSTRAINT org_units_version_check CHECK ((version > 0))
);


--
-- Name: permissions; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.permissions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    code text NOT NULL,
    description text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT permissions_code_check CHECK ((code ~ '^[a-z][a-z0-9_.]*$'::text))
);


--
-- Name: projects; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.projects (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    department_id uuid NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    status text NOT NULL,
    timezone text NOT NULL,
    calendar_id uuid,
    department_kind text GENERATED ALWAYS AS ('department'::text) STORED,
    CONSTRAINT projects_version_check CHECK ((version > 0))
);


--
-- Name: role_permissions; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.role_permissions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    role_id uuid NOT NULL,
    permission_id uuid NOT NULL,
    granted_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: roles; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.roles (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    code text NOT NULL,
    name text NOT NULL,
    description text,
    is_system boolean DEFAULT false NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    CONSTRAINT roles_code_check CHECK ((code ~ '^[A-Z][A-Z0-9_]*$'::text)),
    CONSTRAINT roles_version_check CHECK ((version > 0))
);


--
-- Name: user_roles; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.user_roles (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    role_id uuid NOT NULL,
    assigned_by uuid,
    valid_from timestamp with time zone DEFAULT now() NOT NULL,
    valid_to timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_roles_check CHECK (((valid_to IS NULL) OR (valid_to > valid_from)))
);


--
-- Name: users; Type: TABLE; Schema: people; Owner: -
--

CREATE TABLE people.users (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    employee_no text NOT NULL,
    email text,
    display_name text NOT NULL,
    status text NOT NULL,
    designation_id uuid,
    password_hash text,
    auth_subject text,
    last_login_at timestamp with time zone,
    CONSTRAINT users_version_check CHECK ((version > 0))
);


--
-- Name: goals; Type: TABLE; Schema: review; Owner: -
--

CREATE TABLE review.goals (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    employee_id uuid NOT NULL,
    objective text NOT NULL,
    target jsonb DEFAULT '{}'::jsonb NOT NULL,
    due_date date,
    state text NOT NULL,
    progress numeric(12,4),
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT goals_version_check CHECK ((version > 0))
);


--
-- Name: review_cycles; Type: TABLE; Schema: review; Owner: -
--

CREATE TABLE review.review_cycles (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    kind text NOT NULL,
    name text NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    deadline timestamp with time zone NOT NULL,
    template_id uuid NOT NULL,
    state text NOT NULL,
    created_by uuid NOT NULL,
    CONSTRAINT review_cycles_check CHECK ((period_end >= period_start)),
    CONSTRAINT review_cycles_kind_check CHECK ((kind = ANY (ARRAY['monthly'::text, 'semiannual'::text]))),
    CONSTRAINT review_cycles_version_check CHECK ((version > 0))
);


--
-- Name: review_submissions; Type: TABLE; Schema: review; Owner: -
--

CREATE TABLE review.review_submissions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    review_id uuid NOT NULL,
    kind text NOT NULL,
    parent_id uuid,
    project_id uuid,
    author_id uuid,
    assignee_id uuid,
    recipient_id uuid,
    evidence_id uuid,
    goal_id uuid,
    period_start date,
    period_end date,
    deadline timestamp with time zone,
    submitted_at timestamp with time zone,
    state text NOT NULL,
    revision integer NOT NULL,
    answers jsonb DEFAULT '{}'::jsonb NOT NULL,
    scores jsonb DEFAULT '{}'::jsonb NOT NULL,
    rationale text,
    access_scope jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT review_submissions_check CHECK (((kind <> ALL (ARRAY['ack'::text, 'recipient'::text, 'evidence_link'::text, 'goal_link'::text])) OR (parent_id IS NOT NULL))),
    CONSTRAINT review_submissions_check1 CHECK (((kind <> 'recipient'::text) OR (recipient_id IS NOT NULL))),
    CONSTRAINT review_submissions_check2 CHECK (((kind <> 'evidence_link'::text) OR (evidence_id IS NOT NULL))),
    CONSTRAINT review_submissions_check3 CHECK (((kind <> 'goal_link'::text) OR (goal_id IS NOT NULL))),
    CONSTRAINT review_submissions_check4 CHECK (((kind <> 'publication'::text) OR ((state = 'published'::text) AND (revision > 0) AND (submitted_at IS NOT NULL)))),
    CONSTRAINT review_submissions_kind_check CHECK ((kind = ANY (ARRAY['feedback'::text, 'self'::text, 'formal'::text, 'publication'::text, 'ack'::text, 'recipient'::text, 'evidence_link'::text, 'goal_link'::text]))),
    CONSTRAINT review_submissions_version_check CHECK ((version > 0))
);


--
-- Name: review_templates; Type: TABLE; Schema: review; Owner: -
--

CREATE TABLE review.review_templates (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    template_key uuid NOT NULL,
    revision integer NOT NULL,
    name text NOT NULL,
    state text NOT NULL,
    applicability jsonb DEFAULT '{}'::jsonb NOT NULL,
    definition jsonb DEFAULT '{}'::jsonb NOT NULL,
    published_at timestamp with time zone,
    CONSTRAINT review_templates_version_check CHECK ((version > 0))
);


--
-- Name: reviews; Type: TABLE; Schema: review; Owner: -
--

CREATE TABLE review.reviews (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    cycle_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    admin_id uuid NOT NULL,
    state text NOT NULL,
    draft_results jsonb DEFAULT '{}'::jsonb NOT NULL,
    publication_id uuid,
    publication_kind text GENERATED ALWAYS AS ('publication'::text) STORED,
    publication_state text GENERATED ALWAYS AS ('published'::text) STORED,
    CONSTRAINT reviews_version_check CHECK ((version > 0))
);


--
-- Name: retrospectives; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.retrospectives (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    sprint_id uuid NOT NULL,
    state text NOT NULL,
    entries jsonb DEFAULT '[]'::jsonb NOT NULL,
    published_at timestamp with time zone,
    CONSTRAINT retrospectives_version_check CHECK ((version > 0))
);


--
-- Name: sprint_items; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.sprint_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    sprint_id uuid NOT NULL,
    item_id uuid NOT NULL,
    added_at timestamp with time zone NOT NULL,
    removed_at timestamp with time zone,
    initial_minutes integer NOT NULL,
    remaining_minutes integer NOT NULL,
    metrics jsonb DEFAULT '{}'::jsonb NOT NULL,
    project_id uuid NOT NULL,
    CONSTRAINT sprint_items_check CHECK (((initial_minutes >= 0) AND (remaining_minutes >= 0))),
    CONSTRAINT sprint_items_check1 CHECK (((removed_at IS NULL) OR (removed_at > added_at))),
    CONSTRAINT sprint_items_version_check CHECK ((version > 0))
);


--
-- Name: sprint_snapshots; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.sprint_snapshots (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    sprint_id uuid NOT NULL,
    business_date date NOT NULL,
    user_id uuid,
    scope text NOT NULL,
    revision integer NOT NULL,
    completed_count integer NOT NULL,
    remaining_minutes integer NOT NULL,
    logged_minutes integer NOT NULL,
    capacity_minutes integer NOT NULL,
    metrics jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT sprint_snapshots_check CHECK (((completed_count >= 0) AND (remaining_minutes >= 0) AND (logged_minutes >= 0) AND (capacity_minutes >= 0)))
);


--
-- Name: sprints; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.sprints (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    project_id uuid NOT NULL,
    name text NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    state text NOT NULL,
    started_at timestamp with time zone,
    closed_at timestamp with time zone,
    capacity_rules jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT sprints_check CHECK ((end_date >= start_date)),
    CONSTRAINT sprints_version_check CHECK ((version > 0))
);


--
-- Name: work_assignments; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.work_assignments (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    item_id uuid NOT NULL,
    user_id uuid NOT NULL,
    assigned_by uuid NOT NULL,
    valid_from timestamp with time zone NOT NULL,
    valid_to timestamp with time zone,
    CONSTRAINT work_assignments_check CHECK (((valid_to IS NULL) OR (valid_to > valid_from))),
    CONSTRAINT work_assignments_version_check CHECK ((version > 0))
);


--
-- Name: work_comments; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.work_comments (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    item_id uuid NOT NULL,
    author_id uuid,
    external_author_id uuid,
    body text NOT NULL,
    posted_at timestamp with time zone NOT NULL,
    edited_at timestamp with time zone,
    source text NOT NULL,
    CONSTRAINT work_comments_check CHECK ((num_nonnulls(author_id, external_author_id) >= 1)),
    CONSTRAINT work_comments_version_check CHECK ((version > 0))
);


--
-- Name: work_entries; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.work_entries (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    kind text NOT NULL,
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
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT work_entries_check CHECK (((kind <> ALL (ARRAY['worklog'::text, 'checkin'::text])) OR (project_id IS NOT NULL))),
    CONSTRAINT work_entries_check1 CHECK (((kind <> ALL (ARRAY['worklog'::text, 'leave'::text, 'allocation'::text])) OR (minutes IS NOT NULL))),
    CONSTRAINT work_entries_check2 CHECK (((kind <> 'allocation'::text) OR (sprint_id IS NOT NULL))),
    CONSTRAINT work_entries_check3 CHECK ((((sprint_id IS NULL) AND (item_id IS NULL)) OR (project_id IS NOT NULL))),
    CONSTRAINT work_entries_check4 CHECK (((approved_by IS NULL) OR (approved_by <> user_id))),
    CONSTRAINT work_entries_kind_check CHECK ((kind = ANY (ARRAY['worklog'::text, 'checkin'::text, 'leave'::text, 'allocation'::text]))),
    CONSTRAINT work_entries_minutes_check CHECK (((minutes IS NULL) OR (minutes >= 0))),
    CONSTRAINT work_entries_version_check CHECK ((version > 0))
);


--
-- Name: work_items; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.work_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    project_id uuid NOT NULL,
    kind text NOT NULL,
    title text NOT NULL,
    description text,
    status text NOT NULL,
    severity text,
    category_id uuid,
    creator_id uuid NOT NULL,
    due_date date,
    closed_at timestamp with time zone,
    retro_id uuid,
    retro_entry_key text,
    details jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT work_items_kind_check CHECK ((kind = ANY (ARRAY['ticket'::text, 'action'::text]))),
    CONSTRAINT work_items_version_check CHECK ((version > 0))
);


--
-- Name: work_links; Type: TABLE; Schema: work; Owner: -
--

CREATE TABLE work.work_links (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    item_id uuid NOT NULL,
    related_id uuid NOT NULL,
    kind text NOT NULL,
    CONSTRAINT work_links_check CHECK ((item_id <> related_id)),
    CONSTRAINT work_links_version_check CHECK ((version > 0))
);


--
-- Name: connections connections_pkey; Type: CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.connections
    ADD CONSTRAINT connections_pkey PRIMARY KEY (id);


--
-- Name: connections connections_provider_account_key_key; Type: CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.connections
    ADD CONSTRAINT connections_provider_account_key_key UNIQUE (provider, account_key);


--
-- Name: external_identities external_identities_connection_id_external_account_id_key; Type: CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_identities
    ADD CONSTRAINT external_identities_connection_id_external_account_id_key UNIQUE (connection_id, external_account_id);


--
-- Name: external_identities external_identities_pkey; Type: CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_identities
    ADD CONSTRAINT external_identities_pkey PRIMARY KEY (id);


--
-- Name: external_links external_links_pkey; Type: CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_links
    ADD CONSTRAINT external_links_pkey PRIMARY KEY (id);


--
-- Name: external_records external_records_connection_id_kind_external_id_key; Type: CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_connection_id_kind_external_id_key UNIQUE (connection_id, kind, external_id);


--
-- Name: external_records external_records_pkey; Type: CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_pkey PRIMARY KEY (id);


--
-- Name: ai_outputs ai_outputs_pkey; Type: CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.ai_outputs
    ADD CONSTRAINT ai_outputs_pkey PRIMARY KEY (id);


--
-- Name: conversations conversations_pkey; Type: CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.conversations
    ADD CONSTRAINT conversations_pkey PRIMARY KEY (id);


--
-- Name: embeddings embeddings_pkey; Type: CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.embeddings
    ADD CONSTRAINT embeddings_pkey PRIMARY KEY (id);


--
-- Name: evidence evidence_evidence_key_revision_key; Type: CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_evidence_key_revision_key UNIQUE (evidence_key, revision);


--
-- Name: evidence evidence_pkey; Type: CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_pkey PRIMARY KEY (id);


--
-- Name: messages messages_conversation_id_sequence_key; Type: CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.messages
    ADD CONSTRAINT messages_conversation_id_sequence_key UNIQUE (conversation_id, sequence);


--
-- Name: messages messages_pkey; Type: CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.messages
    ADD CONSTRAINT messages_pkey PRIMARY KEY (id);


--
-- Name: attachments attachments_bucket_object_key_key; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.attachments
    ADD CONSTRAINT attachments_bucket_object_key_key UNIQUE (bucket, object_key);


--
-- Name: attachments attachments_pkey; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.attachments
    ADD CONSTRAINT attachments_pkey PRIMARY KEY (id);


--
-- Name: history history_pkey; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.history
    ADD CONSTRAINT history_pkey PRIMARY KEY (id);


--
-- Name: jobs jobs_dedupe_key_key; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.jobs
    ADD CONSTRAINT jobs_dedupe_key_key UNIQUE (dedupe_key);


--
-- Name: jobs jobs_pkey; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.jobs
    ADD CONSTRAINT jobs_pkey PRIMARY KEY (id);


--
-- Name: notifications notifications_dedupe_key_key; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.notifications
    ADD CONSTRAINT notifications_dedupe_key_key UNIQUE (dedupe_key);


--
-- Name: notifications notifications_pkey; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);


--
-- Name: reports reports_pkey; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.reports
    ADD CONSTRAINT reports_pkey PRIMARY KEY (id);


--
-- Name: reports reports_policy_id_period_start_period_end_revision_key; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.reports
    ADD CONSTRAINT reports_policy_id_period_start_period_end_revision_key UNIQUE (policy_id, period_start, period_end, revision);


--
-- Name: settings settings_kind_setting_key_revision_key; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.settings
    ADD CONSTRAINT settings_kind_setting_key_revision_key UNIQUE (kind, setting_key, revision);


--
-- Name: settings settings_pkey; Type: CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.settings
    ADD CONSTRAINT settings_pkey PRIMARY KEY (id);


--
-- Name: auth_tokens auth_tokens_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.auth_tokens
    ADD CONSTRAINT auth_tokens_pkey PRIMARY KEY (id);


--
-- Name: auth_tokens auth_tokens_token_hash_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.auth_tokens
    ADD CONSTRAINT auth_tokens_token_hash_key UNIQUE (token_hash);


--
-- Name: handover_requirements handover_requirements_handover_id_submission_id_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handover_requirements
    ADD CONSTRAINT handover_requirements_handover_id_submission_id_key UNIQUE (handover_id, submission_id);


--
-- Name: handover_requirements handover_requirements_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handover_requirements
    ADD CONSTRAINT handover_requirements_pkey PRIMARY KEY (id);


--
-- Name: handovers handovers_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handovers
    ADD CONSTRAINT handovers_pkey PRIMARY KEY (id);


--
-- Name: memberships lead_overlap; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT lead_overlap EXCLUDE USING gist (unit_id WITH =, tstzrange(valid_from, valid_to, '[)'::text) WITH &&) WHERE (((role = 'lead'::text) AND (unit_id IS NOT NULL)));


--
-- Name: memberships manager_overlap; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT manager_overlap EXCLUDE USING gist (project_id WITH =, tstzrange(valid_from, valid_to, '[)'::text) WITH &&) WHERE (((role = 'manager'::text) AND (project_id IS NOT NULL)));


--
-- Name: memberships membership_overlap; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT membership_overlap EXCLUDE USING gist (user_id WITH =, COALESCE(unit_id, project_id) WITH =, tstzrange(valid_from, valid_to, '[)'::text) WITH &&);


--
-- Name: memberships memberships_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT memberships_pkey PRIMARY KEY (id);


--
-- Name: memberships one_department_at_a_time; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT one_department_at_a_time EXCLUDE USING gist (user_id WITH =, tstzrange(valid_from, valid_to, '[)'::text) WITH &&) WHERE ((unit_kind = 'department'::text));


--
-- Name: org_units org_units_id_kind_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.org_units
    ADD CONSTRAINT org_units_id_kind_key UNIQUE (id, kind);


--
-- Name: org_units org_units_kind_code_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.org_units
    ADD CONSTRAINT org_units_kind_code_key UNIQUE (kind, code);


--
-- Name: org_units org_units_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.org_units
    ADD CONSTRAINT org_units_pkey PRIMARY KEY (id);


--
-- Name: permissions permissions_code_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.permissions
    ADD CONSTRAINT permissions_code_key UNIQUE (code);


--
-- Name: permissions permissions_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.permissions
    ADD CONSTRAINT permissions_pkey PRIMARY KEY (id);


--
-- Name: projects projects_code_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.projects
    ADD CONSTRAINT projects_code_key UNIQUE (code);


--
-- Name: projects projects_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.projects
    ADD CONSTRAINT projects_pkey PRIMARY KEY (id);


--
-- Name: role_permissions role_permissions_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.role_permissions
    ADD CONSTRAINT role_permissions_pkey PRIMARY KEY (id);


--
-- Name: role_permissions role_permissions_role_id_permission_id_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.role_permissions
    ADD CONSTRAINT role_permissions_role_id_permission_id_key UNIQUE (role_id, permission_id);


--
-- Name: roles roles_code_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.roles
    ADD CONSTRAINT roles_code_key UNIQUE (code);


--
-- Name: roles roles_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.roles
    ADD CONSTRAINT roles_pkey PRIMARY KEY (id);


--
-- Name: user_roles user_roles_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.user_roles
    ADD CONSTRAINT user_roles_pkey PRIMARY KEY (id);


--
-- Name: user_roles user_roles_user_id_role_id_tstzrange_excl; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.user_roles
    ADD CONSTRAINT user_roles_user_id_role_id_tstzrange_excl EXCLUDE USING gist (user_id WITH =, role_id WITH =, tstzrange(valid_from, valid_to, '[)'::text) WITH &&);


--
-- Name: users users_auth_subject_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.users
    ADD CONSTRAINT users_auth_subject_key UNIQUE (auth_subject);


--
-- Name: users users_employee_no_key; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.users
    ADD CONSTRAINT users_employee_no_key UNIQUE (employee_no);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: goals goals_pkey; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.goals
    ADD CONSTRAINT goals_pkey PRIMARY KEY (id);


--
-- Name: review_cycles review_cycles_pkey; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_cycles
    ADD CONSTRAINT review_cycles_pkey PRIMARY KEY (id);


--
-- Name: review_submissions review_submissions_id_review_id_key; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_id_review_id_key UNIQUE (id, review_id);


--
-- Name: review_submissions review_submissions_id_review_id_kind_state_key; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_id_review_id_kind_state_key UNIQUE (id, review_id, kind, state);


--
-- Name: review_submissions review_submissions_pkey; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_pkey PRIMARY KEY (id);


--
-- Name: review_templates review_templates_pkey; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_templates
    ADD CONSTRAINT review_templates_pkey PRIMARY KEY (id);


--
-- Name: review_templates review_templates_template_key_revision_key; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_templates
    ADD CONSTRAINT review_templates_template_key_revision_key UNIQUE (template_key, revision);


--
-- Name: reviews reviews_cycle_id_employee_id_key; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.reviews
    ADD CONSTRAINT reviews_cycle_id_employee_id_key UNIQUE (cycle_id, employee_id);


--
-- Name: reviews reviews_pkey; Type: CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.reviews
    ADD CONSTRAINT reviews_pkey PRIMARY KEY (id);


--
-- Name: work_assignments assignment_overlap; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_assignments
    ADD CONSTRAINT assignment_overlap EXCLUDE USING gist (item_id WITH =, user_id WITH =, tstzrange(valid_from, valid_to, '[)'::text) WITH &&);


--
-- Name: retrospectives retrospectives_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.retrospectives
    ADD CONSTRAINT retrospectives_pkey PRIMARY KEY (id);


--
-- Name: retrospectives retrospectives_sprint_id_key; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.retrospectives
    ADD CONSTRAINT retrospectives_sprint_id_key UNIQUE (sprint_id);


--
-- Name: sprint_items sprint_items_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_items
    ADD CONSTRAINT sprint_items_pkey PRIMARY KEY (id);


--
-- Name: sprint_items sprint_items_sprint_id_item_id_added_at_key; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_items
    ADD CONSTRAINT sprint_items_sprint_id_item_id_added_at_key UNIQUE (sprint_id, item_id, added_at);


--
-- Name: sprint_snapshots sprint_snapshots_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_snapshots
    ADD CONSTRAINT sprint_snapshots_pkey PRIMARY KEY (id);


--
-- Name: sprint_snapshots sprint_snapshots_sprint_id_business_date_user_id_scope_revi_key; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_snapshots
    ADD CONSTRAINT sprint_snapshots_sprint_id_business_date_user_id_scope_revi_key UNIQUE NULLS NOT DISTINCT (sprint_id, business_date, user_id, scope, revision);


--
-- Name: sprints sprints_id_project_id_key; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprints
    ADD CONSTRAINT sprints_id_project_id_key UNIQUE (id, project_id);


--
-- Name: sprints sprints_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprints
    ADD CONSTRAINT sprints_pkey PRIMARY KEY (id);


--
-- Name: work_assignments work_assignments_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_assignments
    ADD CONSTRAINT work_assignments_pkey PRIMARY KEY (id);


--
-- Name: work_comments work_comments_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_comments
    ADD CONSTRAINT work_comments_pkey PRIMARY KEY (id);


--
-- Name: work_entries work_entries_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_pkey PRIMARY KEY (id);


--
-- Name: work_items work_items_id_project_id_key; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_items
    ADD CONSTRAINT work_items_id_project_id_key UNIQUE (id, project_id);


--
-- Name: work_items work_items_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_items
    ADD CONSTRAINT work_items_pkey PRIMARY KEY (id);


--
-- Name: work_links work_links_item_id_related_id_kind_key; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_links
    ADD CONSTRAINT work_links_item_id_related_id_kind_key UNIQUE (item_id, related_id, kind);


--
-- Name: work_links work_links_pkey; Type: CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_links
    ADD CONSTRAINT work_links_pkey PRIMARY KEY (id);


--
-- Name: external_link_uq; Type: INDEX; Schema: integration; Owner: -
--

CREATE UNIQUE INDEX external_link_uq ON integration.external_links USING btree (kind, source_id, target_id, project_id) NULLS NOT DISTINCT;


--
-- Name: repository_owner_uq; Type: INDEX; Schema: integration; Owner: -
--

CREATE UNIQUE INDEX repository_owner_uq ON integration.external_links USING btree (source_id) WHERE (kind = 'project_repository'::text);


--
-- Name: embedding_chunk_uq; Type: INDEX; Schema: intelligence; Owner: -
--

CREATE UNIQUE INDEX embedding_chunk_uq ON intelligence.embeddings USING btree (evidence_id, output_id, model, source_revision, chunk_no) NULLS NOT DISTINCT;


--
-- Name: embedding_hnsw; Type: INDEX; Schema: intelligence; Owner: -
--

CREATE INDEX embedding_hnsw ON intelligence.embeddings USING hnsw (embedding public.vector_cosine_ops);


--
-- Name: evidence_employee_date; Type: INDEX; Schema: intelligence; Owner: -
--

CREATE INDEX evidence_employee_date ON intelligence.evidence USING btree (employee_id, occurred_at);


--
-- Name: history_entity; Type: INDEX; Schema: ops; Owner: -
--

CREATE INDEX history_entity ON ops.history USING btree (entity_kind, entity_id, occurred_at);


--
-- Name: jobs_due; Type: INDEX; Schema: ops; Owner: -
--

CREATE INDEX jobs_due ON ops.jobs USING btree (next_run_at) WHERE (state = 'pending'::text);


--
-- Name: jobs_expired_lease; Type: INDEX; Schema: ops; Owner: -
--

CREATE INDEX jobs_expired_lease ON ops.jobs USING btree (lease_until) WHERE (state = 'running'::text);


--
-- Name: role_permissions_permission_idx; Type: INDEX; Schema: people; Owner: -
--

CREATE INDEX role_permissions_permission_idx ON people.role_permissions USING btree (permission_id);


--
-- Name: user_roles_role_idx; Type: INDEX; Schema: people; Owner: -
--

CREATE INDEX user_roles_role_idx ON people.user_roles USING btree (role_id, user_id);


--
-- Name: users_email_uq; Type: INDEX; Schema: people; Owner: -
--

CREATE UNIQUE INDEX users_email_uq ON people.users USING btree (lower(email));


--
-- Name: publication_revision_uq; Type: INDEX; Schema: review; Owner: -
--

CREATE UNIQUE INDEX publication_revision_uq ON review.review_submissions USING btree (review_id, revision) WHERE (kind = 'publication'::text);


--
-- Name: checkin_uq; Type: INDEX; Schema: work; Owner: -
--

CREATE UNIQUE INDEX checkin_uq ON work.work_entries USING btree (user_id, project_id, business_date) WHERE (kind = 'checkin'::text);


--
-- Name: items_project_status; Type: INDEX; Schema: work; Owner: -
--

CREATE INDEX items_project_status ON work.work_items USING btree (project_id, status);


--
-- Name: one_active_sprint; Type: INDEX; Schema: work; Owner: -
--

CREATE UNIQUE INDEX one_active_sprint ON work.sprints USING btree (project_id) WHERE (state = 'active'::text);


--
-- Name: open_sprint_item; Type: INDEX; Schema: work; Owner: -
--

CREATE UNIQUE INDEX open_sprint_item ON work.sprint_items USING btree (sprint_id, item_id) WHERE (removed_at IS NULL);


--
-- Name: roles protect_system_role; Type: TRIGGER; Schema: people; Owner: -
--

CREATE TRIGGER protect_system_role BEFORE DELETE OR UPDATE ON people.roles FOR EACH ROW EXECUTE FUNCTION people.protect_system_role();


--
-- Name: reviews advance_publication; Type: TRIGGER; Schema: review; Owner: -
--

CREATE TRIGGER advance_publication BEFORE UPDATE ON review.reviews FOR EACH ROW EXECUTE FUNCTION review.advance_publication();


--
-- Name: review_submissions freeze_publication; Type: TRIGGER; Schema: review; Owner: -
--

CREATE TRIGGER freeze_publication BEFORE DELETE OR UPDATE ON review.review_submissions FOR EACH ROW EXECUTE FUNCTION review.freeze_publication();


--
-- Name: external_identities external_identities_connection_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_identities
    ADD CONSTRAINT external_identities_connection_id_fkey FOREIGN KEY (connection_id) REFERENCES integration.connections(id) ON DELETE RESTRICT;


--
-- Name: external_identities external_identities_user_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_identities
    ADD CONSTRAINT external_identities_user_id_fkey FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: external_identities external_identities_verified_by_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_identities
    ADD CONSTRAINT external_identities_verified_by_fkey FOREIGN KEY (verified_by) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: external_links external_links_project_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_links
    ADD CONSTRAINT external_links_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: external_links external_links_source_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_links
    ADD CONSTRAINT external_links_source_id_fkey FOREIGN KEY (source_id) REFERENCES integration.external_records(id) ON DELETE RESTRICT;


--
-- Name: external_links external_links_target_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_links
    ADD CONSTRAINT external_links_target_id_fkey FOREIGN KEY (target_id) REFERENCES integration.external_records(id) ON DELETE RESTRICT;


--
-- Name: external_records external_records_author_identity_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_author_identity_id_fkey FOREIGN KEY (author_identity_id) REFERENCES integration.external_identities(id) ON DELETE RESTRICT;


--
-- Name: external_records external_records_comment_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_comment_id_fkey FOREIGN KEY (comment_id) REFERENCES work.work_comments(id) ON DELETE RESTRICT;


--
-- Name: external_records external_records_connection_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_connection_id_fkey FOREIGN KEY (connection_id) REFERENCES integration.connections(id) ON DELETE RESTRICT;


--
-- Name: external_records external_records_item_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_item_id_fkey FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- Name: external_records external_records_parent_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES integration.external_records(id) ON DELETE RESTRICT;


--
-- Name: external_records external_records_project_id_fkey; Type: FK CONSTRAINT; Schema: integration; Owner: -
--

ALTER TABLE ONLY integration.external_records
    ADD CONSTRAINT external_records_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: ai_outputs ai_outputs_employee_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.ai_outputs
    ADD CONSTRAINT ai_outputs_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: ai_outputs ai_outputs_item_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.ai_outputs
    ADD CONSTRAINT ai_outputs_item_id_fkey FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- Name: ai_outputs ai_outputs_project_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.ai_outputs
    ADD CONSTRAINT ai_outputs_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: ai_outputs ai_outputs_review_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.ai_outputs
    ADD CONSTRAINT ai_outputs_review_id_fkey FOREIGN KEY (review_id) REFERENCES review.reviews(id) ON DELETE RESTRICT;


--
-- Name: ai_outputs ai_outputs_sprint_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.ai_outputs
    ADD CONSTRAINT ai_outputs_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;


--
-- Name: conversations conversations_owner_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.conversations
    ADD CONSTRAINT conversations_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: conversations conversations_project_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.conversations
    ADD CONSTRAINT conversations_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: embeddings embeddings_evidence_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.embeddings
    ADD CONSTRAINT embeddings_evidence_id_fkey FOREIGN KEY (evidence_id) REFERENCES intelligence.evidence(id) ON DELETE RESTRICT;


--
-- Name: embeddings embeddings_output_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.embeddings
    ADD CONSTRAINT embeddings_output_id_fkey FOREIGN KEY (output_id) REFERENCES intelligence.ai_outputs(id) ON DELETE RESTRICT;


--
-- Name: evidence evidence_assigner_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_assigner_id_fkey FOREIGN KEY (assigner_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: evidence evidence_department_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_department_id_fkey FOREIGN KEY (department_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;


--
-- Name: evidence evidence_employee_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: evidence evidence_manager_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_manager_id_fkey FOREIGN KEY (manager_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: evidence evidence_project_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: evidence evidence_sprint_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.evidence
    ADD CONSTRAINT evidence_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;


--
-- Name: messages messages_conversation_id_fkey; Type: FK CONSTRAINT; Schema: intelligence; Owner: -
--

ALTER TABLE ONLY intelligence.messages
    ADD CONSTRAINT messages_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES intelligence.conversations(id) ON DELETE RESTRICT;


--
-- Name: attachments attachments_owner_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.attachments
    ADD CONSTRAINT attachments_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: history history_actor_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.history
    ADD CONSTRAINT history_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: jobs jobs_connection_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.jobs
    ADD CONSTRAINT jobs_connection_id_fkey FOREIGN KEY (connection_id) REFERENCES integration.connections(id) ON DELETE RESTRICT;


--
-- Name: jobs jobs_notification_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.jobs
    ADD CONSTRAINT jobs_notification_id_fkey FOREIGN KEY (notification_id) REFERENCES ops.notifications(id) ON DELETE RESTRICT;


--
-- Name: jobs jobs_parent_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.jobs
    ADD CONSTRAINT jobs_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES ops.jobs(id) ON DELETE RESTRICT;


--
-- Name: jobs jobs_report_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.jobs
    ADD CONSTRAINT jobs_report_id_fkey FOREIGN KEY (report_id) REFERENCES ops.reports(id) ON DELETE RESTRICT;


--
-- Name: notifications notifications_policy_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.notifications
    ADD CONSTRAINT notifications_policy_id_fkey FOREIGN KEY (policy_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;


--
-- Name: notifications notifications_recipient_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.notifications
    ADD CONSTRAINT notifications_recipient_id_fkey FOREIGN KEY (recipient_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: reports reports_attachment_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.reports
    ADD CONSTRAINT reports_attachment_id_fkey FOREIGN KEY (attachment_id) REFERENCES ops.attachments(id) ON DELETE RESTRICT;


--
-- Name: reports reports_policy_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.reports
    ADD CONSTRAINT reports_policy_id_fkey FOREIGN KEY (policy_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;


--
-- Name: settings settings_owner_id_fkey; Type: FK CONSTRAINT; Schema: ops; Owner: -
--

ALTER TABLE ONLY ops.settings
    ADD CONSTRAINT settings_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: auth_tokens auth_tokens_invited_by_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.auth_tokens
    ADD CONSTRAINT auth_tokens_invited_by_fkey FOREIGN KEY (invited_by) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: auth_tokens auth_tokens_user_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.auth_tokens
    ADD CONSTRAINT auth_tokens_user_id_fkey FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: handover_requirements handover_requirements_handover_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handover_requirements
    ADD CONSTRAINT handover_requirements_handover_id_fkey FOREIGN KEY (handover_id) REFERENCES people.handovers(id) ON DELETE RESTRICT;


--
-- Name: handover_requirements handover_requirements_submission_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handover_requirements
    ADD CONSTRAINT handover_requirements_submission_id_fkey FOREIGN KEY (submission_id) REFERENCES review.review_submissions(id) ON DELETE RESTRICT;


--
-- Name: handovers handovers_incoming_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handovers
    ADD CONSTRAINT handovers_incoming_id_fkey FOREIGN KEY (incoming_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: handovers handovers_outgoing_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handovers
    ADD CONSTRAINT handovers_outgoing_id_fkey FOREIGN KEY (outgoing_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: handovers handovers_project_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handovers
    ADD CONSTRAINT handovers_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: handovers handovers_requested_by_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handovers
    ADD CONSTRAINT handovers_requested_by_fkey FOREIGN KEY (requested_by) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: handovers handovers_unit_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.handovers
    ADD CONSTRAINT handovers_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;


--
-- Name: memberships memberships_actor_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT memberships_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: memberships memberships_emergency_handover_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT memberships_emergency_handover_id_fkey FOREIGN KEY (emergency_handover_id) REFERENCES people.handovers(id);


--
-- Name: memberships memberships_project_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT memberships_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: memberships memberships_unit_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT memberships_unit_id_fkey FOREIGN KEY (unit_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;


--
-- Name: memberships memberships_unit_id_unit_kind_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT memberships_unit_id_unit_kind_fkey FOREIGN KEY (unit_id, unit_kind) REFERENCES people.org_units(id, kind);


--
-- Name: memberships memberships_user_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.memberships
    ADD CONSTRAINT memberships_user_id_fkey FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: org_units org_units_parent_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.org_units
    ADD CONSTRAINT org_units_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;


--
-- Name: projects projects_calendar_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.projects
    ADD CONSTRAINT projects_calendar_id_fkey FOREIGN KEY (calendar_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;


--
-- Name: projects projects_department_id_department_kind_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.projects
    ADD CONSTRAINT projects_department_id_department_kind_fkey FOREIGN KEY (department_id, department_kind) REFERENCES people.org_units(id, kind);


--
-- Name: projects projects_department_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.projects
    ADD CONSTRAINT projects_department_id_fkey FOREIGN KEY (department_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;


--
-- Name: role_permissions role_permissions_granted_by_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.role_permissions
    ADD CONSTRAINT role_permissions_granted_by_fkey FOREIGN KEY (granted_by) REFERENCES people.users(id);


--
-- Name: role_permissions role_permissions_permission_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.role_permissions
    ADD CONSTRAINT role_permissions_permission_id_fkey FOREIGN KEY (permission_id) REFERENCES people.permissions(id);


--
-- Name: role_permissions role_permissions_role_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.role_permissions
    ADD CONSTRAINT role_permissions_role_id_fkey FOREIGN KEY (role_id) REFERENCES people.roles(id);


--
-- Name: user_roles user_roles_assigned_by_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.user_roles
    ADD CONSTRAINT user_roles_assigned_by_fkey FOREIGN KEY (assigned_by) REFERENCES people.users(id);


--
-- Name: user_roles user_roles_role_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.user_roles
    ADD CONSTRAINT user_roles_role_id_fkey FOREIGN KEY (role_id) REFERENCES people.roles(id);


--
-- Name: user_roles user_roles_user_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.user_roles
    ADD CONSTRAINT user_roles_user_id_fkey FOREIGN KEY (user_id) REFERENCES people.users(id);


--
-- Name: users users_designation_id_fkey; Type: FK CONSTRAINT; Schema: people; Owner: -
--

ALTER TABLE ONLY people.users
    ADD CONSTRAINT users_designation_id_fkey FOREIGN KEY (designation_id) REFERENCES people.org_units(id) ON DELETE RESTRICT;


--
-- Name: goals goals_employee_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.goals
    ADD CONSTRAINT goals_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: review_cycles review_cycles_created_by_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_cycles
    ADD CONSTRAINT review_cycles_created_by_fkey FOREIGN KEY (created_by) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: review_cycles review_cycles_template_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_cycles
    ADD CONSTRAINT review_cycles_template_id_fkey FOREIGN KEY (template_id) REFERENCES review.review_templates(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_assignee_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_assignee_id_fkey FOREIGN KEY (assignee_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_author_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_author_id_fkey FOREIGN KEY (author_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_evidence_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_evidence_id_fkey FOREIGN KEY (evidence_id) REFERENCES intelligence.evidence(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_goal_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_goal_id_fkey FOREIGN KEY (goal_id) REFERENCES review.goals(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_parent_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES review.review_submissions(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_parent_id_review_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_parent_id_review_id_fkey FOREIGN KEY (parent_id, review_id) REFERENCES review.review_submissions(id, review_id);


--
-- Name: review_submissions review_submissions_project_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_recipient_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_recipient_id_fkey FOREIGN KEY (recipient_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: review_submissions review_submissions_review_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.review_submissions
    ADD CONSTRAINT review_submissions_review_id_fkey FOREIGN KEY (review_id) REFERENCES review.reviews(id) ON DELETE RESTRICT;


--
-- Name: reviews reviews_admin_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.reviews
    ADD CONSTRAINT reviews_admin_id_fkey FOREIGN KEY (admin_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: reviews reviews_cycle_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.reviews
    ADD CONSTRAINT reviews_cycle_id_fkey FOREIGN KEY (cycle_id) REFERENCES review.review_cycles(id) ON DELETE RESTRICT;


--
-- Name: reviews reviews_employee_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.reviews
    ADD CONSTRAINT reviews_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: reviews reviews_publication_id_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.reviews
    ADD CONSTRAINT reviews_publication_id_fkey FOREIGN KEY (publication_id) REFERENCES review.review_submissions(id) ON DELETE RESTRICT;


--
-- Name: reviews reviews_publication_id_id_publication_kind_publication_sta_fkey; Type: FK CONSTRAINT; Schema: review; Owner: -
--

ALTER TABLE ONLY review.reviews
    ADD CONSTRAINT reviews_publication_id_id_publication_kind_publication_sta_fkey FOREIGN KEY (publication_id, id, publication_kind, publication_state) REFERENCES review.review_submissions(id, review_id, kind, state);


--
-- Name: retrospectives retrospectives_sprint_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.retrospectives
    ADD CONSTRAINT retrospectives_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;


--
-- Name: sprint_items sprint_items_item_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_items
    ADD CONSTRAINT sprint_items_item_id_fkey FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- Name: sprint_items sprint_items_item_id_project_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_items
    ADD CONSTRAINT sprint_items_item_id_project_id_fkey FOREIGN KEY (item_id, project_id) REFERENCES work.work_items(id, project_id);


--
-- Name: sprint_items sprint_items_sprint_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_items
    ADD CONSTRAINT sprint_items_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;


--
-- Name: sprint_items sprint_items_sprint_id_project_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_items
    ADD CONSTRAINT sprint_items_sprint_id_project_id_fkey FOREIGN KEY (sprint_id, project_id) REFERENCES work.sprints(id, project_id);


--
-- Name: sprint_snapshots sprint_snapshots_sprint_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_snapshots
    ADD CONSTRAINT sprint_snapshots_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;


--
-- Name: sprint_snapshots sprint_snapshots_user_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprint_snapshots
    ADD CONSTRAINT sprint_snapshots_user_id_fkey FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: sprints sprints_project_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.sprints
    ADD CONSTRAINT sprints_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: work_assignments work_assignments_assigned_by_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_assignments
    ADD CONSTRAINT work_assignments_assigned_by_fkey FOREIGN KEY (assigned_by) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: work_assignments work_assignments_item_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_assignments
    ADD CONSTRAINT work_assignments_item_id_fkey FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- Name: work_assignments work_assignments_user_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_assignments
    ADD CONSTRAINT work_assignments_user_id_fkey FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: work_comments work_comments_author_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_comments
    ADD CONSTRAINT work_comments_author_id_fkey FOREIGN KEY (author_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: work_comments work_comments_external_author_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_comments
    ADD CONSTRAINT work_comments_external_author_id_fkey FOREIGN KEY (external_author_id) REFERENCES integration.external_identities(id) ON DELETE RESTRICT;


--
-- Name: work_comments work_comments_item_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_comments
    ADD CONSTRAINT work_comments_item_id_fkey FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- Name: work_entries work_entries_approved_by_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_approved_by_fkey FOREIGN KEY (approved_by) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: work_entries work_entries_item_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_item_id_fkey FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- Name: work_entries work_entries_item_id_project_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_item_id_project_id_fkey FOREIGN KEY (item_id, project_id) REFERENCES work.work_items(id, project_id);


--
-- Name: work_entries work_entries_project_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: work_entries work_entries_sprint_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_sprint_id_fkey FOREIGN KEY (sprint_id) REFERENCES work.sprints(id) ON DELETE RESTRICT;


--
-- Name: work_entries work_entries_sprint_id_project_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_sprint_id_project_id_fkey FOREIGN KEY (sprint_id, project_id) REFERENCES work.sprints(id, project_id);


--
-- Name: work_entries work_entries_user_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_entries
    ADD CONSTRAINT work_entries_user_id_fkey FOREIGN KEY (user_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: work_items work_items_category_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_items
    ADD CONSTRAINT work_items_category_id_fkey FOREIGN KEY (category_id) REFERENCES ops.settings(id) ON DELETE RESTRICT;


--
-- Name: work_items work_items_creator_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_items
    ADD CONSTRAINT work_items_creator_id_fkey FOREIGN KEY (creator_id) REFERENCES people.users(id) ON DELETE RESTRICT;


--
-- Name: work_items work_items_project_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_items
    ADD CONSTRAINT work_items_project_id_fkey FOREIGN KEY (project_id) REFERENCES people.projects(id) ON DELETE RESTRICT;


--
-- Name: work_items work_items_retro_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_items
    ADD CONSTRAINT work_items_retro_id_fkey FOREIGN KEY (retro_id) REFERENCES work.retrospectives(id) ON DELETE RESTRICT;


--
-- Name: work_links work_links_item_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_links
    ADD CONSTRAINT work_links_item_id_fkey FOREIGN KEY (item_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- Name: work_links work_links_related_id_fkey; Type: FK CONSTRAINT; Schema: work; Owner: -
--

ALTER TABLE ONLY work.work_links
    ADD CONSTRAINT work_links_related_id_fkey FOREIGN KEY (related_id) REFERENCES work.work_items(id) ON DELETE RESTRICT;


--
-- PostgreSQL database dump complete
--

\unrestrict lSLJXN78N4McjxTphbWxODoIkSNOLzwIDMxkcWGOOB9b65ByVHtCsOB5xtHYpwN

