# 0004 — Row-Level Security design

- Status: accepted
- Date: 2026-12-11

## Decision
- Roles: `finance_owner` owns every object and runs migrations/seed/backups; `finance_api`
  (no SUPERUSER, no BYPASSRLS) is used by api and worker.
- RLS is **ENABLEd, not FORCEd**. The owner therefore bypasses policies, which lets the
  `SECURITY DEFINER` helpers (`app.actor_role`, `app.visible_entity_ids`, `app.can_see_account`)
  read `memberships`/`account_grants` without infinite recursion. The API never uses the owner.
- The actor is carried in transaction-local settings `app.user_id` / `app.service_account_id`
  (`set_config(..., true)`), so pooled connections never leak an identity across requests.
- Policies enforce **roles as well as visibility** (second layer behind FastAPI RBAC):
  - read: member of the entity; accounts/transactions/splits also obey `account_grants`;
  - accounts & categories: write = approver+, delete account = owner;
  - memberships, account grants, service accounts, entity updates: owner;
  - transactions/splits: editor may write only `draft`/`proposed`; approver+ may approve;
  - service accounts act as `editor` at most (read + propose), never approve;
  - audit_log: read by owner and viewer; no write policy (triggers write it).
- Account restriction semantics: a member with **no** grants in an entity sees all its accounts;
  with one or more grants, only the granted ones.
- Every child row stores `entity_id` and references its parent by `(id, entity_id)`, so a row
  can never be attached to a parent in a different entity.

## Consequences
- New tables must enable RLS; `tests/integration/test_rls_basics.py` fails otherwise.
- Policies are SQL in `backend/migrations/sql/`; changing them needs a new migration.
