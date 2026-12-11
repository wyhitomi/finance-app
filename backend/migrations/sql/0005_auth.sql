-- Authentication: passkeys (WebAuthn), TOTP fallback, server-side sessions, invitations,
-- rate limiting and account lockout.
--
-- Before login there is no actor, so RLS hides every user. The pre-login steps go through
-- narrow SECURITY DEFINER functions in schema `auth`; each does one thing and returns only
-- what that step needs. finance_api has no direct access to credentials, TOTP secrets,
-- challenges or rate-limit counters.

CREATE SCHEMA auth AUTHORIZATION finance_owner;
GRANT USAGE ON SCHEMA auth TO finance_api;

ALTER TABLE users
  ADD COLUMN failed_login_count int NOT NULL DEFAULT 0,
  ADD COLUMN locked_until timestamptz;

CREATE TABLE webauthn_credentials (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id        uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  credential_id  bytea NOT NULL,
  public_key     bytea NOT NULL,
  sign_count     bigint NOT NULL DEFAULT 0,
  transports     text[] NOT NULL DEFAULT '{}',
  name           text NOT NULL DEFAULT 'Passkey',
  created_at     timestamptz NOT NULL DEFAULT now(),
  last_used_at   timestamptz,
  CONSTRAINT webauthn_credentials_credential_id_key UNIQUE (credential_id)
);
CREATE INDEX webauthn_credentials_user_idx ON webauthn_credentials (user_id);

CREATE TABLE user_totp (
  user_id         uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
  secret_enc      bytea NOT NULL,       -- AES-GCM encrypted with FINAPP_ENCRYPTION_KEY
  confirmed_at    timestamptz,
  last_used_step  bigint,               -- replay protection
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  token_hash    bytea NOT NULL,          -- SHA-256 of the cookie token
  method        text NOT NULL CHECK (method IN ('passkey', 'totp')),
  created_at    timestamptz NOT NULL DEFAULT now(),
  last_seen_at  timestamptz NOT NULL DEFAULT now(),
  expires_at    timestamptz NOT NULL,
  revoked_at    timestamptz,
  ip            inet,
  user_agent    text,
  CONSTRAINT sessions_token_hash_key UNIQUE (token_hash)
);
CREATE INDEX sessions_user_idx ON sessions (user_id);

-- Invitations: no open sign-up. An invitation either enrolls a passkey for an existing user
-- (user_id set; used to bootstrap the seeded first user) or creates a new user, optionally
-- with a membership in an entity.
CREATE TABLE invitations (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  token_hash    bytea NOT NULL,
  email         text NOT NULL CHECK (email = lower(email)),
  display_name  text,
  user_id       uuid REFERENCES users (id) ON DELETE CASCADE,
  entity_id     uuid REFERENCES entities (id) ON DELETE CASCADE,
  role          member_role,
  invited_by    uuid REFERENCES users (id),
  created_at    timestamptz NOT NULL DEFAULT now(),
  expires_at    timestamptz NOT NULL,
  accepted_at   timestamptz,
  CONSTRAINT invitations_token_hash_key UNIQUE (token_hash),
  CONSTRAINT invitations_role_with_entity CHECK ((entity_id IS NULL) = (role IS NULL))
);

CREATE TABLE auth_challenges (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  purpose        text NOT NULL CHECK (purpose IN ('login', 'register')),
  challenge      bytea NOT NULL,
  user_id        uuid REFERENCES users (id) ON DELETE CASCADE,
  invitation_id  uuid REFERENCES invitations (id) ON DELETE CASCADE,
  expires_at     timestamptz NOT NULL
);

CREATE TABLE auth_attempts (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  key           text NOT NULL,
  attempted_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX auth_attempts_key_time_idx ON auth_attempts (key, attempted_at);

-- ----------------------------------------------------------------- RLS for logged-in use
ALTER TABLE webauthn_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_totp            ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions             ENABLE ROW LEVEL SECURITY;
ALTER TABLE invitations          ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth_challenges      ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth_attempts        ENABLE ROW LEVEL SECURITY;

GRANT SELECT (id, user_id, name, created_at, last_used_at), UPDATE (name), DELETE
  ON webauthn_credentials TO finance_api;
CREATE POLICY webauthn_credentials_self ON webauthn_credentials FOR ALL TO finance_api
  USING (user_id = app.current_user_id()) WITH CHECK (user_id = app.current_user_id());

GRANT SELECT (id, user_id, method, created_at, last_seen_at, expires_at, revoked_at, ip,
              user_agent), UPDATE (revoked_at)
  ON sessions TO finance_api;
CREATE POLICY sessions_self ON sessions FOR ALL TO finance_api
  USING (user_id = app.current_user_id()) WITH CHECK (user_id = app.current_user_id());

GRANT SELECT (id, email, display_name, user_id, entity_id, role, invited_by, created_at,
              expires_at, accepted_at), INSERT, DELETE
  ON invitations TO finance_api;
CREATE POLICY invitations_owner ON invitations FOR ALL TO finance_api
  USING (entity_id IS NOT NULL AND app.has_role(entity_id, 'owner'))
  WITH CHECK (entity_id IS NOT NULL AND user_id IS NULL AND app.has_role(entity_id, 'owner')
              AND invited_by = app.current_user_id());
-- user_totp, auth_challenges, auth_attempts: no grants; definer functions only.

-- ----------------------------------------------------------------- audit
CREATE TRIGGER webauthn_credentials_audit AFTER INSERT OR UPDATE OR DELETE ON webauthn_credentials
  FOR EACH ROW EXECUTE FUNCTION app.audit_row('public_key');
CREATE TRIGGER user_totp_audit AFTER INSERT OR UPDATE OR DELETE ON user_totp
  FOR EACH ROW EXECUTE FUNCTION app.audit_row('secret_enc');
CREATE TRIGGER sessions_audit AFTER INSERT OR UPDATE OF revoked_at OR DELETE ON sessions
  FOR EACH ROW EXECUTE FUNCTION app.audit_row('token_hash');
CREATE TRIGGER invitations_audit AFTER INSERT OR UPDATE OR DELETE ON invitations
  FOR EACH ROW EXECUTE FUNCTION app.audit_row('token_hash');

-- ----------------------------------------------------------------- definer functions
-- Rate limit: record one hit for `p_key` and say whether the limit is exceeded.
CREATE FUNCTION auth.hit_rate_limit(p_key text, p_window interval, p_max int)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  hits int;
BEGIN
  DELETE FROM auth_attempts WHERE attempted_at < now() - interval '1 day';
  INSERT INTO auth_attempts (key) VALUES (p_key);
  SELECT count(*) INTO hits FROM auth_attempts
   WHERE key = p_key AND attempted_at > now() - p_window;
  RETURN hits > p_max;
END $$;

CREATE FUNCTION auth.store_challenge(p_purpose text, p_challenge bytea, p_user uuid,
                                     p_invitation uuid, p_ttl interval)
RETURNS uuid LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  DELETE FROM auth_challenges WHERE expires_at < now();
  INSERT INTO auth_challenges (purpose, challenge, user_id, invitation_id, expires_at)
  VALUES (p_purpose, p_challenge, p_user, p_invitation, now() + p_ttl)
  RETURNING id;
$$;

-- Single use: the challenge is deleted when consumed.
CREATE FUNCTION auth.consume_challenge(p_id uuid, p_purpose text)
RETURNS TABLE (challenge bytea, user_id uuid, invitation_id uuid)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  DELETE FROM auth_challenges c
   WHERE c.id = p_id AND c.purpose = p_purpose AND c.expires_at > now()
  RETURNING c.challenge, c.user_id, c.invitation_id;
$$;

CREATE FUNCTION auth.lookup_credential(p_credential_id bytea)
RETURNS TABLE (user_id uuid, public_key bytea, sign_count bigint, is_active boolean,
               locked_until timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT c.user_id, c.public_key, c.sign_count, u.is_active, u.locked_until
    FROM webauthn_credentials c JOIN users u ON u.id = c.user_id
   WHERE c.credential_id = p_credential_id;
$$;

CREATE FUNCTION auth.touch_credential(p_credential_id bytea, p_sign_count bigint)
RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE webauthn_credentials SET sign_count = p_sign_count, last_used_at = now()
   WHERE credential_id = p_credential_id;
$$;

CREATE FUNCTION auth.user_credential_ids(p_user uuid)
RETURNS SETOF bytea LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT credential_id FROM webauthn_credentials WHERE user_id = p_user;
$$;

-- Adds a passkey. Allowed for the logged-in user themself, or while accepting an
-- invitation (the caller passes the challenge-bound invitation id).
CREATE FUNCTION auth.add_credential(p_user uuid, p_credential_id bytea, p_public_key bytea,
                                    p_sign_count bigint, p_transports text[], p_name text)
RETURNS uuid LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  INSERT INTO webauthn_credentials (user_id, credential_id, public_key, sign_count,
                                    transports, name)
  VALUES (p_user, p_credential_id, p_public_key, p_sign_count, p_transports, p_name)
  RETURNING id;
$$;

CREATE FUNCTION auth.lookup_user_by_email(p_email text)
RETURNS TABLE (user_id uuid, is_active boolean, locked_until timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT id, is_active, locked_until FROM users WHERE email = lower(p_email);
$$;

-- Counts a failed login and locks the user after p_max consecutive failures.
CREATE FUNCTION auth.register_login_failure(p_user uuid, p_max int, p_lock interval)
RETURNS timestamptz LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE users
     SET failed_login_count = failed_login_count + 1,
         locked_until = CASE WHEN failed_login_count + 1 >= p_max THEN now() + p_lock
                             ELSE locked_until END
   WHERE id = p_user
  RETURNING locked_until;
$$;

CREATE FUNCTION auth.register_login_success(p_user uuid)
RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE users SET failed_login_count = 0, locked_until = NULL
   WHERE id = p_user AND (failed_login_count <> 0 OR locked_until IS NOT NULL);
$$;

CREATE FUNCTION auth.create_session(p_user uuid, p_token_hash bytea, p_method text,
                                    p_ttl interval, p_ip inet, p_user_agent text)
RETURNS uuid LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  INSERT INTO sessions (user_id, token_hash, method, expires_at, ip, user_agent)
  VALUES (p_user, p_token_hash, p_method, now() + p_ttl, p_ip, left(p_user_agent, 300))
  RETURNING id;
$$;

-- Returns the user of a valid session (absolute expiry + idle timeout) and refreshes it.
CREATE FUNCTION auth.resolve_session(p_token_hash bytea, p_idle interval)
RETURNS TABLE (session_id uuid, user_id uuid)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE sessions s SET last_seen_at = now()
    FROM users u
   WHERE s.token_hash = p_token_hash AND u.id = s.user_id AND u.is_active
     AND s.revoked_at IS NULL AND s.expires_at > now() AND s.last_seen_at > now() - p_idle
  RETURNING s.id, s.user_id;
$$;

CREATE FUNCTION auth.revoke_session(p_token_hash bytea)
RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE sessions SET revoked_at = now() WHERE token_hash = p_token_hash AND revoked_at IS NULL;
$$;

CREATE FUNCTION auth.lookup_invitation(p_token_hash bytea)
RETURNS TABLE (id uuid, email text, display_name text, user_id uuid, entity_name text,
               role member_role)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT i.id, i.email, coalesce(u.display_name, i.display_name), i.user_id, e.name, i.role
    FROM invitations i
    LEFT JOIN users u ON u.id = i.user_id
    LEFT JOIN entities e ON e.id = i.entity_id
   WHERE i.token_hash = p_token_hash AND i.accepted_at IS NULL AND i.expires_at > now();
$$;

-- Accepts an invitation: creates the user if needed and the membership if any.
CREATE FUNCTION auth.accept_invitation(p_invitation uuid, p_display_name text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  inv invitations%ROWTYPE;
  uid uuid;
BEGIN
  SELECT * INTO inv FROM invitations
   WHERE id = p_invitation AND accepted_at IS NULL AND expires_at > now()
   FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'invitation is not valid' USING ERRCODE = 'no_data_found';
  END IF;
  uid := inv.user_id;
  IF uid IS NULL THEN
    SELECT id INTO uid FROM users WHERE email = inv.email;
  END IF;
  IF uid IS NULL THEN
    INSERT INTO users (email, display_name)
    VALUES (inv.email, coalesce(nullif(trim(p_display_name), ''), inv.display_name, inv.email))
    RETURNING id INTO uid;
  END IF;
  IF inv.entity_id IS NOT NULL THEN
    INSERT INTO memberships (entity_id, user_id, role) VALUES (inv.entity_id, uid, inv.role)
    ON CONFLICT (entity_id, user_id) DO NOTHING;
  END IF;
  UPDATE invitations SET accepted_at = now(), user_id = uid WHERE id = inv.id;
  RETURN uid;
END $$;

CREATE FUNCTION auth.get_totp(p_user uuid)
RETURNS TABLE (secret_enc bytea, confirmed boolean, last_used_step bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT secret_enc, confirmed_at IS NOT NULL, last_used_step FROM user_totp WHERE user_id = p_user;
$$;

-- Starting a setup replaces any unconfirmed secret; a confirmed one is only replaced by the
-- logged-in user themself (enforced in the API).
CREATE FUNCTION auth.begin_totp(p_user uuid, p_secret_enc bytea)
RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  INSERT INTO user_totp (user_id, secret_enc) VALUES (p_user, p_secret_enc)
  ON CONFLICT (user_id) DO UPDATE
    SET secret_enc = EXCLUDED.secret_enc, confirmed_at = NULL, last_used_step = NULL;
$$;

-- Records a used time step; returns false if it (or a later one) was already used (replay).
CREATE FUNCTION auth.use_totp_step(p_user uuid, p_step bigint, p_confirm boolean)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH upd AS (
    UPDATE user_totp
       SET last_used_step = p_step,
           confirmed_at = CASE WHEN p_confirm THEN coalesce(confirmed_at, now())
                               ELSE confirmed_at END
     WHERE user_id = p_user AND (last_used_step IS NULL OR last_used_step < p_step)
       AND (p_confirm OR confirmed_at IS NOT NULL)
    RETURNING 1
  )
  SELECT EXISTS (SELECT 1 FROM upd);
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA auth FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA auth TO finance_api;

-- Service-account bearer tokens (used by the MCP server in a later phase).
CREATE FUNCTION auth.resolve_service_account(p_token_hash bytea)
RETURNS TABLE (id uuid, scopes text[])
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE service_accounts SET last_used_at = now()
   WHERE token_hash = p_token_hash AND revoked_at IS NULL AND expires_at > now()
  RETURNING id, scopes;
$$;
REVOKE ALL ON FUNCTION auth.resolve_service_account(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.resolve_service_account(bytea) TO finance_api;

-- Bearer-token use touches last_used_at on every request: keep that out of the audit log.
DROP TRIGGER service_accounts_audit ON service_accounts;
CREATE TRIGGER service_accounts_audit
  AFTER INSERT OR DELETE OR UPDATE OF entity_id, name, token_prefix, token_hash, scopes,
                                     expires_at, revoked_at
  ON service_accounts FOR EACH ROW EXECUTE FUNCTION app.audit_row('token_hash');
