-- Core multi-tenant data model.
-- Conventions: UUID keys, money in BIGINT cents + ISO 4217 currency, business dates as DATE,
-- every tenant-scoped row carries entity_id; composite FKs (id, entity_id) keep children
-- inside the same entity as their parents, which keeps RLS policies simple and sound.

CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION finance_owner;
GRANT USAGE ON SCHEMA app TO finance_api;

CREATE DOMAIN currency_code AS char(3) CHECK (VALUE ~ '^[A-Z]{3}$');

CREATE TYPE entity_kind AS ENUM ('personal', 'family', 'company');
CREATE TYPE member_role AS ENUM ('owner', 'approver', 'editor', 'viewer');
CREATE TYPE account_type AS ENUM (
  'checking', 'savings', 'wallet', 'credit_card', 'investment', 'savings_box', 'cash'
);
CREATE TYPE category_kind AS ENUM ('income', 'expense');
CREATE TYPE transaction_status AS ENUM ('draft', 'proposed', 'approved', 'reconciled');

CREATE TABLE tenants (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email         text NOT NULL CHECK (email = lower(email) AND position('@' IN email) > 1),
  display_name  text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 200),
  locale        text NOT NULL DEFAULT 'pt-BR',
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT users_email_key UNIQUE (email)
);

CREATE TABLE entities (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         uuid NOT NULL REFERENCES tenants (id),
  name              text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  kind              entity_kind NOT NULL,
  default_currency  currency_code NOT NULL DEFAULT 'BRL',
  tax_id            text,
  created_at        timestamptz NOT NULL DEFAULT now(),
  archived_at       timestamptz,
  CONSTRAINT entities_tenant_name_key UNIQUE (tenant_id, name)
);
CREATE INDEX entities_tenant_idx ON entities (tenant_id);

CREATE TABLE memberships (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_id   uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  user_id     uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  role        member_role NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT memberships_entity_user_key UNIQUE (entity_id, user_id)
);
CREATE INDEX memberships_user_idx ON memberships (user_id);

CREATE TABLE accounts (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_id             uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  name                  text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  type                  account_type NOT NULL,
  currency              currency_code NOT NULL DEFAULT 'BRL',
  opening_balance_cents bigint NOT NULL DEFAULT 0,
  opening_balance_date  date,
  institution           text,
  created_at            timestamptz NOT NULL DEFAULT now(),
  archived_at           timestamptz,
  CONSTRAINT accounts_id_entity_key UNIQUE (id, entity_id),
  CONSTRAINT accounts_entity_name_key UNIQUE (entity_id, name)
);

-- Optional per-account restriction. If a member has at least one grant in an entity,
-- they see only the granted accounts of that entity; with no grants they see all of them.
CREATE TABLE account_grants (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_id   uuid NOT NULL,
  user_id     uuid NOT NULL,
  account_id  uuid NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT account_grants_user_account_key UNIQUE (user_id, account_id),
  CONSTRAINT account_grants_account_fk FOREIGN KEY (account_id, entity_id)
    REFERENCES accounts (id, entity_id) ON DELETE CASCADE,
  CONSTRAINT account_grants_membership_fk FOREIGN KEY (entity_id, user_id)
    REFERENCES memberships (entity_id, user_id) ON DELETE CASCADE
);
CREATE INDEX account_grants_entity_user_idx ON account_grants (entity_id, user_id);

-- Hierarchical chart of accounts per entity.
CREATE TABLE categories (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_id   uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  parent_id   uuid,
  name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  kind        category_kind NOT NULL,
  dre_line    text,  -- income statement (DRE) line code, used by a later phase
  created_at  timestamptz NOT NULL DEFAULT now(),
  archived_at timestamptz,
  CONSTRAINT categories_id_entity_key UNIQUE (id, entity_id),
  CONSTRAINT categories_parent_fk FOREIGN KEY (parent_id, entity_id)
    REFERENCES categories (id, entity_id),
  CONSTRAINT categories_not_own_parent CHECK (parent_id IS NULL OR parent_id <> id)
);
CREATE UNIQUE INDEX categories_sibling_name_key
  ON categories (entity_id, coalesce(parent_id, '00000000-0000-0000-0000-000000000000'), name);

CREATE TABLE service_accounts (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_id     uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  name          text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  token_prefix  text NOT NULL,           -- first chars, to identify a token in UIs/logs
  token_hash    bytea NOT NULL,          -- SHA-256 of the full token; never the token itself
  scopes        text[] NOT NULL DEFAULT '{}',
  expires_at    timestamptz NOT NULL,
  created_by    uuid REFERENCES users (id),
  created_at    timestamptz NOT NULL DEFAULT now(),
  revoked_at    timestamptz,
  last_used_at  timestamptz,
  CONSTRAINT service_accounts_token_hash_key UNIQUE (token_hash),
  CONSTRAINT service_accounts_id_entity_key UNIQUE (id, entity_id)
);

CREATE TABLE transactions (
  id                             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_id                      uuid NOT NULL,
  account_id                     uuid NOT NULL,
  status                         transaction_status NOT NULL DEFAULT 'draft',
  cash_date                      date NOT NULL,      -- cash basis (regime de caixa)
  accrual_date                   date NOT NULL,      -- accrual basis (competência)
  amount_cents                   bigint NOT NULL,    -- signed: negative = outflow
  currency                       currency_code NOT NULL DEFAULT 'BRL',
  description                    text NOT NULL DEFAULT '',
  counterparty                   text,
  notes                          text,
  transfer_group_id              uuid,               -- links the two legs of a transfer
  created_by_user_id             uuid REFERENCES users (id),
  created_by_service_account_id  uuid REFERENCES service_accounts (id),
  approved_by_user_id            uuid REFERENCES users (id),
  approved_at                    timestamptz,
  created_at                     timestamptz NOT NULL DEFAULT now(),
  updated_at                     timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT transactions_id_entity_key UNIQUE (id, entity_id),
  CONSTRAINT transactions_account_fk FOREIGN KEY (account_id, entity_id)
    REFERENCES accounts (id, entity_id),
  CONSTRAINT transactions_single_creator CHECK (
    NOT (created_by_user_id IS NOT NULL AND created_by_service_account_id IS NOT NULL)
  ),
  CONSTRAINT transactions_approval_consistent CHECK (
    (status IN ('approved', 'reconciled')) = (approved_at IS NOT NULL)
  )
);
CREATE INDEX transactions_entity_cash_date_idx ON transactions (entity_id, cash_date);
CREATE INDEX transactions_entity_accrual_date_idx ON transactions (entity_id, accrual_date);
CREATE INDEX transactions_account_idx ON transactions (account_id, cash_date);
CREATE INDEX transactions_transfer_group_idx ON transactions (transfer_group_id)
  WHERE transfer_group_id IS NOT NULL;

-- Splits (partidas) distribute a transaction's amount across categories.
CREATE TABLE splits (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_id       uuid NOT NULL,
  transaction_id  uuid NOT NULL,
  category_id     uuid,
  amount_cents    bigint NOT NULL,
  memo            text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT splits_transaction_fk FOREIGN KEY (transaction_id, entity_id)
    REFERENCES transactions (id, entity_id) ON DELETE CASCADE,
  CONSTRAINT splits_category_fk FOREIGN KEY (category_id, entity_id)
    REFERENCES categories (id, entity_id)
);
CREATE INDEX splits_transaction_idx ON splits (transaction_id);
CREATE INDEX splits_category_idx ON splits (category_id);

-- A transaction with splits must have them sum to its amount. Checked at COMMIT so the
-- transaction and its splits can be written in any order within one database transaction.
CREATE FUNCTION app.check_split_total() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  tx_id uuid;
  tx_amount bigint;
  split_count int;
  split_total bigint;
BEGIN
  IF TG_TABLE_NAME = 'transactions' THEN
    tx_id := NEW.id;
  ELSIF TG_OP = 'DELETE' THEN
    tx_id := OLD.transaction_id;
  ELSE
    tx_id := NEW.transaction_id;
  END IF;
  SELECT amount_cents INTO tx_amount FROM transactions WHERE id = tx_id;
  IF NOT FOUND THEN
    RETURN NULL;  -- transaction deleted; splits cascade
  END IF;
  SELECT count(*), coalesce(sum(amount_cents), 0) INTO split_count, split_total
    FROM splits WHERE transaction_id = tx_id;
  IF split_count > 0 AND split_total <> tx_amount THEN
    RAISE EXCEPTION 'splits of transaction % sum to %, expected %', tx_id, split_total, tx_amount
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER splits_total_on_split
  AFTER INSERT OR UPDATE OR DELETE ON splits
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.check_split_total();
CREATE CONSTRAINT TRIGGER splits_total_on_transaction
  AFTER INSERT OR UPDATE OF amount_cents ON transactions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.check_split_total();

CREATE FUNCTION app.touch_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$;
CREATE TRIGGER transactions_touch BEFORE UPDATE ON transactions
  FOR EACH ROW EXECUTE FUNCTION app.touch_updated_at();

-- Append-only audit trail (rows are written by triggers added in a later migration).
CREATE TABLE audit_log (
  id                        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at               timestamptz NOT NULL DEFAULT now(),
  entity_id                 uuid,
  actor_user_id             uuid,
  actor_service_account_id  uuid,
  action                    text NOT NULL CHECK (action IN ('INSERT', 'UPDATE', 'DELETE')),
  table_name                text NOT NULL,
  row_id                    text,
  before                    jsonb,
  after                     jsonb
);
CREATE INDEX audit_log_entity_time_idx ON audit_log (entity_id, occurred_at);
CREATE INDEX audit_log_row_idx ON audit_log (table_name, row_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON
  tenants, users, entities, memberships, accounts, account_grants, categories,
  service_accounts, transactions, splits
  TO finance_api;
GRANT SELECT ON audit_log TO finance_api;
