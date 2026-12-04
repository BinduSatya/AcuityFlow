#!/bin/sh
set -eu

psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set ON_ERROR_STOP=1 \
    --set db_name="$POSTGRES_DB" <<'SQL'
\getenv migrate_password ACUITY_MIGRATE_PASSWORD
\getenv api_password ACUITY_API_PASSWORD
\getenv worker_password ACUITY_WORKER_PASSWORD

CREATE ROLE acuity_migrate LOGIN PASSWORD :'migrate_password';
CREATE ROLE acuity_api LOGIN PASSWORD :'api_password';
CREATE ROLE acuity_worker LOGIN PASSWORD :'worker_password';

REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db_name" TO acuity_migrate, acuity_api, acuity_worker;
GRANT CREATE ON DATABASE :"db_name" TO acuity_migrate;
GRANT CREATE ON SCHEMA public TO acuity_migrate;

CREATE EXTENSION vector;
CREATE EXTENSION pgcrypto;
CREATE EXTENSION btree_gist;
SQL
