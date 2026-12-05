\set ON_ERROR_STOP on
BEGIN;
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='acuityflow_query') THEN
   CREATE ROLE acuityflow_query LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
 END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS analytics_security;
REVOKE ALL ON SCHEMA analytics_security FROM PUBLIC;
CREATE OR REPLACE FUNCTION analytics_security.project_allowed(project uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
 SELECT current_setting('acuityflow.organisation', true) = 'org-phase2-demo'
 AND EXISTS (
   SELECT 1 FROM people.users u
   WHERE u.id = nullif(current_setting('acuityflow.actor', true),'')::uuid AND u.status='active'
   AND (
     EXISTS (SELECT 1 FROM people.user_roles ur JOIN people.roles r ON r.id=ur.role_id
       WHERE ur.user_id=u.id AND r.code='ADMIN' AND r.is_active
         AND ur.valid_from <= transaction_timestamp() AND (ur.valid_to IS NULL OR ur.valid_to > transaction_timestamp()))
     OR EXISTS (SELECT 1 FROM people.memberships m WHERE m.user_id=u.id AND m.project_id=project
       AND m.valid_from <= transaction_timestamp() AND (m.valid_to IS NULL OR m.valid_to > transaction_timestamp()))
   )
 );
$$;
REVOKE ALL ON FUNCTION analytics_security.project_allowed(uuid) FROM PUBLIC;
GRANT USAGE ON SCHEMA analytics_security,work TO acuityflow_query;
GRANT EXECUTE ON FUNCTION analytics_security.project_allowed(uuid) TO acuityflow_query;
GRANT CONNECT ON DATABASE acuityflow TO acuityflow_query;
ALTER ROLE acuityflow_query SET default_transaction_read_only=on;
ALTER ROLE acuityflow_query SET statement_timeout='3s';
ALTER ROLE acuityflow_query SET search_path=pg_catalog;
ALTER TABLE work.work_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.sprints ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.sprint_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE work.work_assignments ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS analytics_items ON work.work_items;
CREATE POLICY analytics_items ON work.work_items FOR SELECT TO acuityflow_query USING (analytics_security.project_allowed(project_id));
DROP POLICY IF EXISTS analytics_sprints ON work.sprints;
CREATE POLICY analytics_sprints ON work.sprints FOR SELECT TO acuityflow_query USING (analytics_security.project_allowed(project_id));
DROP POLICY IF EXISTS analytics_members ON work.sprint_items;
CREATE POLICY analytics_members ON work.sprint_items FOR SELECT TO acuityflow_query USING (analytics_security.project_allowed(project_id));
DROP POLICY IF EXISTS analytics_assignments ON work.work_assignments;
CREATE POLICY analytics_assignments ON work.work_assignments FOR SELECT TO acuityflow_query USING (
 EXISTS (SELECT 1 FROM work.work_items i WHERE i.id=item_id));
GRANT SELECT (id,project_id,title,status,severity) ON work.work_items TO acuityflow_query;
GRANT SELECT (id,project_id,name,state,start_date,end_date) ON work.sprints TO acuityflow_query;
GRANT SELECT (id,project_id,sprint_id,item_id,added_at,removed_at,initial_minutes,remaining_minutes) ON work.sprint_items TO acuityflow_query;
GRANT SELECT (id,item_id,user_id,valid_from,valid_to) ON work.work_assignments TO acuityflow_query;
COMMIT;
