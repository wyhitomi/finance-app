-- Fix: the default privileges of the finance_owner role (roles.sql) had already granted
-- finance_api full DML on the authentication tables, which made the column-level GRANTs of
-- 0005 ineffective (e.g. sessions.token_hash was readable). Reset to exactly what the API
-- needs; everything else goes through the auth.* SECURITY DEFINER functions.
REVOKE ALL ON webauthn_credentials, user_totp, sessions, invitations, auth_challenges,
  auth_attempts FROM finance_api;

GRANT SELECT (id, user_id, name, created_at, last_used_at), UPDATE (name), DELETE
  ON webauthn_credentials TO finance_api;
GRANT SELECT (id, user_id, method, created_at, last_seen_at, expires_at, revoked_at, ip,
              user_agent), UPDATE (revoked_at)
  ON sessions TO finance_api;
GRANT SELECT (id, email, display_name, user_id, entity_id, role, invited_by, created_at,
              expires_at, accepted_at), INSERT, DELETE
  ON invitations TO finance_api;

-- service_accounts.token_hash must not be readable either.
REVOKE SELECT ON service_accounts FROM finance_api;
GRANT SELECT (id, entity_id, name, token_prefix, scopes, expires_at, created_by, created_at,
              revoked_at, last_used_at)
  ON service_accounts TO finance_api;

-- New tables must opt in to API access explicitly from now on.
ALTER DEFAULT PRIVILEGES FOR ROLE finance_owner IN SCHEMA public
  REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM finance_api;
