-- Application roles and default privileges. Single source of truth: executed by
-- 10-roles.sh on a fresh Postgres volume AND by the test suite (backend/tests/conftest.py),
-- so tests run with exactly the production grants. Idempotent.
--   finance_owner — owns the schema; used by migrations, seed and backups.
--   finance_api   — used by api/worker; NO superuser, NO BYPASSRLS.
SELECT set_config('finapp.owner_pw', :'owner_pw', false),
       set_config('finapp.api_pw', :'api_pw', false);

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_owner') THEN
    EXECUTE format('CREATE ROLE finance_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
                   'NOBYPASSRLS PASSWORD %L', current_setting('finapp.owner_pw'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_api') THEN
    EXECUTE format('CREATE ROLE finance_api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
                   'NOBYPASSRLS PASSWORD %L', current_setting('finapp.api_pw'));
  END IF;
  -- Enforce the attributes even if the roles already existed.
  EXECUTE format('ALTER ROLE finance_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
                 'NOBYPASSRLS PASSWORD %L', current_setting('finapp.owner_pw'));
  EXECUTE format('ALTER ROLE finance_api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
                 'NOBYPASSRLS PASSWORD %L', current_setting('finapp.api_pw'));
  EXECUTE format('ALTER DATABASE %I OWNER TO finance_owner', current_database());
END $$;

SELECT set_config('finapp.owner_pw', '', false), set_config('finapp.api_pw', '', false);

ALTER SCHEMA public OWNER TO finance_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO finance_api;
-- Objects created later by finance_owner are usable by the API (RLS still applies).
-- Tables holding secrets revoke this explicitly in their migration.
ALTER DEFAULT PRIVILEGES FOR ROLE finance_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO finance_api;
ALTER DEFAULT PRIVILEGES FOR ROLE finance_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO finance_api;
