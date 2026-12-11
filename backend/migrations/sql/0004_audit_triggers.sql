-- Audit trail: every INSERT/UPDATE/DELETE on business tables is recorded by a trigger, with
-- the acting user or service account (from the RLS actor settings), the time, and the row
-- before and after. audit_log is append-only for everyone, including the table owner.

ALTER TABLE audit_log ADD COLUMN db_role text NOT NULL DEFAULT current_user;

CREATE FUNCTION app.audit_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  before_row jsonb := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) END;
  after_row  jsonb := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) END;
  subject    jsonb := coalesce(after_row, before_row);
  redacted   text;
BEGIN
  -- TG_ARGV lists secret columns that must never be copied into the log.
  FOREACH redacted IN ARRAY coalesce(TG_ARGV, ARRAY[]::text[]) LOOP
    IF before_row ? redacted THEN before_row := before_row || jsonb_build_object(redacted, '[redacted]'); END IF;
    IF after_row  ? redacted THEN after_row  := after_row  || jsonb_build_object(redacted, '[redacted]'); END IF;
  END LOOP;

  IF TG_OP = 'UPDATE' AND before_row = after_row THEN
    RETURN NULL;  -- no-op update
  END IF;

  INSERT INTO audit_log (entity_id, actor_user_id, actor_service_account_id, action,
                         table_name, row_id, before, after, db_role)
  VALUES (
    CASE WHEN TG_TABLE_NAME = 'entities' THEN (subject->>'id')::uuid
         ELSE (subject->>'entity_id')::uuid END,
    app.current_user_id(),
    app.current_service_account_id(),
    TG_OP,
    TG_TABLE_NAME,
    subject->>'id',
    before_row,
    after_row,
    session_user
  );
  RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION app.audit_row() FROM PUBLIC;

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['tenants', 'users', 'entities', 'memberships', 'accounts',
                           'account_grants', 'categories', 'transactions', 'splits'] LOOP
    EXECUTE format('CREATE TRIGGER %I AFTER INSERT OR UPDATE OR DELETE ON %I '
                   'FOR EACH ROW EXECUTE FUNCTION app.audit_row()', t || '_audit', t);
  END LOOP;
END $$;
CREATE TRIGGER service_accounts_audit AFTER INSERT OR UPDATE OR DELETE ON service_accounts
  FOR EACH ROW EXECUTE FUNCTION app.audit_row('token_hash');

-- Append-only: block UPDATE/DELETE/TRUNCATE for every role (the owner included).
CREATE FUNCTION app.audit_log_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only' USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION app.audit_log_immutable();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION app.audit_log_immutable();
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON audit_log FROM finance_api;
