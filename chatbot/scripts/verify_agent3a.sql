\set ON_ERROR_STOP on
SELECT count(*) AS physical_tables FROM information_schema.tables
WHERE table_schema IN ('people','work','integration','review','intelligence','ops')
  AND table_type = 'BASE TABLE';
SELECT count(*) AS work_items FROM work.work_items;
SELECT count(*) AS users FROM people.users;
SELECT count(*) AS sprint_items FROM work.sprint_items;
SET ROLE acuityflow_analytics;
SELECT current_user AS analytics_role;
SELECT count(*) AS visible_approved_tables FROM information_schema.tables
WHERE table_schema IN ('people','work');
SELECT has_table_privilege('acuityflow_analytics','work.work_items','SELECT') AS can_read_work_items;
SELECT has_table_privilege('acuityflow_analytics','people.users','SELECT') AS can_read_users;
SELECT has_schema_privilege('acuityflow_analytics','ops','USAGE') AS can_use_ops_schema;
