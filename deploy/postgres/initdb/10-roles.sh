#!/bin/sh
# Runs once, on an empty data directory (docker-entrypoint-initdb.d).
# Creates the two application roles:
#   finance_owner — owns the schema; used by migrations, seed and backups.
#   finance_api   — used by api/worker; NO superuser, NO BYPASSRLS.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v owner_pw="$FINAPP_DB_OWNER_PASSWORD" -v api_pw="$FINAPP_DB_API_PASSWORD" <<'SQL'
CREATE ROLE finance_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'owner_pw';
CREATE ROLE finance_api   LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'api_pw';
SELECT format('ALTER DATABASE %I OWNER TO finance_owner', current_database()) \gexec
ALTER SCHEMA public OWNER TO finance_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO finance_api;
-- Objects created later by finance_owner are usable by the API (RLS still applies).
ALTER DEFAULT PRIVILEGES FOR ROLE finance_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO finance_api;
ALTER DEFAULT PRIVILEGES FOR ROLE finance_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO finance_api;
SQL
