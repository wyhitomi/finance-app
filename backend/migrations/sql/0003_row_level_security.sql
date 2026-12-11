-- Row-Level Security.
--
-- The API connects as finance_api (no BYPASSRLS) and, inside each database transaction, runs
--   SELECT set_config('app.user_id', '<uuid>', true)            -- a person, or
--   SELECT set_config('app.service_account_id', '<uuid>', true) -- a service account.
-- Without either, every policy evaluates to false and nothing is visible.
--
-- RLS is ENABLEd (not FORCEd): the table owner finance_owner bypasses it. That lets the
-- SECURITY DEFINER helpers below (owned by finance_owner) read memberships without recursing
-- into their own policies. finance_owner is only used by migrations, seed and backups.

-- ---------------------------------------------------------------- actor helpers
CREATE FUNCTION app.current_user_id() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('app.user_id', true), '')::uuid
$$;

CREATE FUNCTION app.current_service_account_id() RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting('app.service_account_id', true), '')::uuid
$$;

CREATE FUNCTION app.role_rank(r member_role) RETURNS int
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE r WHEN 'viewer' THEN 1 WHEN 'editor' THEN 2
                WHEN 'approver' THEN 3 WHEN 'owner' THEN 4 END
$$;

-- Effective role of the current actor in an entity (NULL = no access).
-- Service accounts act as 'editor' at most: they can read and propose, never approve,
-- and the API additionally restricts them by scope.
CREATE FUNCTION app.actor_role(p_entity uuid) RETURNS member_role
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT m.role FROM memberships m
   WHERE m.entity_id = p_entity AND m.user_id = app.current_user_id()
  UNION ALL
  SELECT 'editor'::member_role FROM service_accounts s
   WHERE s.entity_id = p_entity AND s.id = app.current_service_account_id()
     AND s.revoked_at IS NULL AND s.expires_at > now()
  LIMIT 1
$$;

CREATE FUNCTION app.has_role(p_entity uuid, p_min member_role) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(app.role_rank(app.actor_role(p_entity)) >= app.role_rank(p_min), false)
$$;

CREATE FUNCTION app.visible_entity_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT m.entity_id FROM memberships m WHERE m.user_id = app.current_user_id()
  UNION
  SELECT s.entity_id FROM service_accounts s
   WHERE s.id = app.current_service_account_id()
     AND s.revoked_at IS NULL AND s.expires_at > now()
$$;

-- Account visibility: the entity must be visible and, if the user has any account grant in
-- that entity, the account must be one of the granted ones.
CREATE FUNCTION app.can_see_account(p_account uuid, p_entity uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT p_entity IN (SELECT app.visible_entity_ids())
     AND (
       NOT EXISTS (SELECT 1 FROM account_grants g
                    WHERE g.entity_id = p_entity AND g.user_id = app.current_user_id())
       OR EXISTS (SELECT 1 FROM account_grants g
                   WHERE g.account_id = p_account AND g.user_id = app.current_user_id())
     )
$$;

REVOKE ALL ON FUNCTION app.actor_role(uuid), app.visible_entity_ids(),
  app.can_see_account(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA app TO finance_api;

-- ---------------------------------------------------------------- enable RLS
ALTER TABLE tenants          ENABLE ROW LEVEL SECURITY;
ALTER TABLE users            ENABLE ROW LEVEL SECURITY;
ALTER TABLE entities         ENABLE ROW LEVEL SECURITY;
ALTER TABLE memberships      ENABLE ROW LEVEL SECURITY;
ALTER TABLE accounts         ENABLE ROW LEVEL SECURITY;
ALTER TABLE account_grants   ENABLE ROW LEVEL SECURITY;
ALTER TABLE categories       ENABLE ROW LEVEL SECURITY;
ALTER TABLE service_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE transactions     ENABLE ROW LEVEL SECURITY;
ALTER TABLE splits           ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log        ENABLE ROW LEVEL SECURITY;

-- ---------------------------------------------------------------- tenants / users
CREATE POLICY tenants_read ON tenants FOR SELECT TO finance_api
  USING (id IN (SELECT e.tenant_id FROM entities e));  -- entities RLS applies here

-- Users see themselves and people who share at least one visible entity.
CREATE POLICY users_read ON users FOR SELECT TO finance_api
  USING (id = app.current_user_id()
         OR id IN (SELECT m.user_id FROM memberships m));  -- memberships RLS applies
CREATE POLICY users_update_self ON users FOR UPDATE TO finance_api
  USING (id = app.current_user_id()) WITH CHECK (id = app.current_user_id());

-- ---------------------------------------------------------------- entities / memberships
CREATE POLICY entities_read ON entities FOR SELECT TO finance_api
  USING (id IN (SELECT app.visible_entity_ids()));
CREATE POLICY entities_update ON entities FOR UPDATE TO finance_api
  USING (app.has_role(id, 'owner')) WITH CHECK (app.has_role(id, 'owner'));

CREATE POLICY memberships_read ON memberships FOR SELECT TO finance_api
  USING (entity_id IN (SELECT app.visible_entity_ids()));
CREATE POLICY memberships_insert ON memberships FOR INSERT TO finance_api
  WITH CHECK (app.has_role(entity_id, 'owner'));
CREATE POLICY memberships_update ON memberships FOR UPDATE TO finance_api
  USING (app.has_role(entity_id, 'owner')) WITH CHECK (app.has_role(entity_id, 'owner'));
CREATE POLICY memberships_delete ON memberships FOR DELETE TO finance_api
  USING (app.has_role(entity_id, 'owner'));

-- ---------------------------------------------------------------- accounts / grants
CREATE POLICY accounts_read ON accounts FOR SELECT TO finance_api
  USING (app.can_see_account(id, entity_id));
CREATE POLICY accounts_insert ON accounts FOR INSERT TO finance_api
  WITH CHECK (app.has_role(entity_id, 'approver'));
CREATE POLICY accounts_update ON accounts FOR UPDATE TO finance_api
  USING (app.can_see_account(id, entity_id) AND app.has_role(entity_id, 'approver'))
  WITH CHECK (app.has_role(entity_id, 'approver'));
CREATE POLICY accounts_delete ON accounts FOR DELETE TO finance_api
  USING (app.can_see_account(id, entity_id) AND app.has_role(entity_id, 'owner'));

CREATE POLICY account_grants_read ON account_grants FOR SELECT TO finance_api
  USING (user_id = app.current_user_id() OR app.has_role(entity_id, 'owner'));
CREATE POLICY account_grants_write ON account_grants FOR ALL TO finance_api
  USING (app.has_role(entity_id, 'owner')) WITH CHECK (app.has_role(entity_id, 'owner'));

-- ---------------------------------------------------------------- categories
CREATE POLICY categories_read ON categories FOR SELECT TO finance_api
  USING (entity_id IN (SELECT app.visible_entity_ids()));
CREATE POLICY categories_write ON categories FOR ALL TO finance_api
  USING (app.has_role(entity_id, 'approver')) WITH CHECK (app.has_role(entity_id, 'approver'));

-- ---------------------------------------------------------------- service accounts
CREATE POLICY service_accounts_owner ON service_accounts FOR ALL TO finance_api
  USING (app.has_role(entity_id, 'owner')) WITH CHECK (app.has_role(entity_id, 'owner'));
CREATE POLICY service_accounts_self ON service_accounts FOR SELECT TO finance_api
  USING (id = app.current_service_account_id());

-- ---------------------------------------------------------------- transactions / splits
-- editors (and service accounts) may only keep rows pending; approvers may approve.
CREATE FUNCTION app.can_write_transaction(p_entity uuid, p_status transaction_status)
RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT app.has_role(p_entity, 'approver')
      OR (app.has_role(p_entity, 'editor') AND p_status IN ('draft', 'proposed'))
$$;
GRANT EXECUTE ON FUNCTION app.can_write_transaction(uuid, transaction_status) TO finance_api;

CREATE POLICY transactions_read ON transactions FOR SELECT TO finance_api
  USING (app.can_see_account(account_id, entity_id));
CREATE POLICY transactions_insert ON transactions FOR INSERT TO finance_api
  WITH CHECK (app.can_see_account(account_id, entity_id)
              AND app.can_write_transaction(entity_id, status));
CREATE POLICY transactions_update ON transactions FOR UPDATE TO finance_api
  USING (app.can_see_account(account_id, entity_id)
         AND app.can_write_transaction(entity_id, status))
  WITH CHECK (app.can_see_account(account_id, entity_id)
              AND app.can_write_transaction(entity_id, status));
CREATE POLICY transactions_delete ON transactions FOR DELETE TO finance_api
  USING (app.can_see_account(account_id, entity_id)
         AND app.can_write_transaction(entity_id, status));

-- Splits follow their transaction (the subquery is itself filtered by transactions RLS).
CREATE POLICY splits_read ON splits FOR SELECT TO finance_api
  USING (EXISTS (SELECT 1 FROM transactions t WHERE t.id = transaction_id));
CREATE POLICY splits_write ON splits FOR ALL TO finance_api
  USING (EXISTS (SELECT 1 FROM transactions t WHERE t.id = transaction_id
                  AND app.can_write_transaction(t.entity_id, t.status)))
  WITH CHECK (EXISTS (SELECT 1 FROM transactions t WHERE t.id = transaction_id
                       AND app.can_write_transaction(t.entity_id, t.status)));

-- ---------------------------------------------------------------- audit log
-- Readable by owners and viewers (accounting) of the entity. Rows are written by triggers.
CREATE POLICY audit_log_read ON audit_log FOR SELECT TO finance_api
  USING (entity_id IS NOT NULL
         AND app.actor_role(entity_id) IN ('owner', 'viewer'));
