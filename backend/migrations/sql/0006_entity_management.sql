-- Entity creation: there is no INSERT policy on entities, because a new entity has no
-- members yet. This function lets an owner of any entity in a tenant create another entity
-- in the same tenant, and makes the creator its owner, atomically.
CREATE FUNCTION app.create_entity(p_tenant uuid, p_name text, p_kind entity_kind,
                                  p_currency currency_code)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  uid uuid := app.current_user_id();
  new_id uuid;
BEGIN
  IF uid IS NULL OR NOT EXISTS (
    SELECT 1 FROM memberships m JOIN entities e ON e.id = m.entity_id
     WHERE m.user_id = uid AND m.role = 'owner' AND e.tenant_id = p_tenant
  ) THEN
    RAISE EXCEPTION 'only an owner in this tenant can create entities'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  INSERT INTO entities (tenant_id, name, kind, default_currency)
  VALUES (p_tenant, p_name, p_kind, p_currency) RETURNING id INTO new_id;
  INSERT INTO memberships (entity_id, user_id, role) VALUES (new_id, uid, 'owner');
  RETURN new_id;
END $$;
REVOKE ALL ON FUNCTION app.create_entity(uuid, text, entity_kind, currency_code) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.create_entity(uuid, text, entity_kind, currency_code) TO finance_api;

-- Every entity keeps at least one owner.
CREATE FUNCTION app.keep_one_owner() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF OLD.role = 'owner'
     AND (TG_OP = 'DELETE' OR NEW.role <> 'owner')
     AND EXISTS (SELECT 1 FROM entities WHERE id = OLD.entity_id)
     AND NOT EXISTS (SELECT 1 FROM memberships
                      WHERE entity_id = OLD.entity_id AND role = 'owner' AND id <> OLD.id) THEN
    RAISE EXCEPTION 'an entity must keep at least one owner' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER memberships_keep_one_owner
  AFTER UPDATE OF role OR DELETE ON memberships
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.keep_one_owner();
