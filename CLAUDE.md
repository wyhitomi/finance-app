# CLAUDE.md — conventions for this repository

Self-hosted, multi-tenant finance manager (replaces MoneyWiz + cash-book spreadsheets) for a
family group: personal, family and company entities.

## Language
- Talk to the maintainer in **Brazilian Portuguese**.
- Code, identifiers, table names, commit messages and code comments: **English**.
- UI text: **pt-BR**, always through translation catalogs (`frontend/src/locales/<lng>/*.json`,
  `backend/app/i18n/locales/<lng>.json`). Never hard-code user-facing strings.

## Workflow
- Small, tested commits following Conventional Commits (`feat:`, `fix:`, `chore:`, `ci:`, `docs:`, `test:`).
- Before each commit run `make check` (lint + types + tests). Do not move on with failures.
- Hard-to-reverse decision not covered here → ask. Easy to reverse → pick the simplest and write a
  short ADR in `docs/decisions/NNNN-title.md`.
- **Never commit real financial data.** Fixtures and seeds use fictitious data only
  (`example.test` e-mails, invented balances).

## Stack
Backend: Python 3.12, FastAPI, SQLAlchemy 2 async (asyncpg), Alembic, Pydantic v2, Procrastinate
(Postgres-backed queue), `webauthn`, `pyotp`. Managed with **uv** (`backend/`).
Database: PostgreSQL 16 with Row-Level Security. Storage: S3-compatible (MinIO locally).
Frontend: React + Vite + TypeScript, installable PWA, mobile-first, react-i18next with ICU.
Edge: Caddy. Quality: ruff, mypy --strict, pytest (+testcontainers); eslint, prettier, vitest.

## Data rules
- Money: always integer **cents** in `BIGINT` + ISO 4217 `currency` (`CHAR(3)`, default `BRL`).
  Never floats.
- Transactions have `cash_date` (cash basis) and `accrual_date` (accrual basis), both `DATE`.
- Timezone for business dates: `America/Sao_Paulo`. Timestamps are `timestamptz`.
- Every tenant-scoped row carries `entity_id` (denormalised where needed) so RLS can filter it.

## Security model (two layers)
1. **API RBAC**: FastAPI dependencies check the caller's role on the entity
   (`owner` > `approver` > `editor` > `viewer`; service accounts read and propose, never approve).
2. **Row-Level Security**: the API connects as `finance_api` (no `BYPASSRLS`; RLS is ENABLEd
   on every business table). Each DB transaction sets the actor with
   `set_config('app.user_id', ..., true)` (= `SET LOCAL`) or `app.service_account_id`, see
   `app/db/session.py`. Policies filter by membership, role and, if present, `account_grants`.
   Helpers live in schema `app` (`app.visible_entity_ids()`, `app.has_role()`, ...).
- Migrations/seed run as `finance_owner`. Never give the API that role.
- Since migration 0007, new tables are NOT granted to `finance_api` by default: each migration
  grants exactly what the API needs. Never grant SELECT on secret columns (token hashes,
  public keys, TOTP secrets); never `select(Model)` on tables that have them.
- Roles and default privileges live in `deploy/postgres/initdb/roles.sql`, which the tests
  also execute: keep test and production grants identical.
- Isolation tests in `backend/tests/isolation/` are the most important acceptance tests: any change
  touching tables or policies must keep them green and add cases for new tables.
- Every write is recorded in `audit_log` (append-only, written by DB triggers).
- No open sign-up: first user comes from the seed, the next ones by invitation.

## Layout
- `backend/app/` — `api/` routes + RBAC deps, `auth/`, `db/`, `i18n/`, `worker/`, `mcp/` (stub).
- `backend/migrations/` — Alembic; RLS policies live in migrations.
- `frontend/src/` — React app; `locales/` catalogs.
- `deploy/` — Compose, Caddyfile, `.env.example`, `backup/` scripts.
- `docs/decisions/` — ADRs.

## Commands
`make help` lists everything. Key ones: `make dev`, `make check`, `make migrate`, `make seed`.
Tests use testcontainers; set `TEST_DATABASE_URL` (superuser URL of a disposable Postgres 16) to run
against an existing server instead.

## Out of scope until later phases
OFX/CSV/PDF import, credit-card statements, investments, budgets, DRE reports, MCP server (only a
stub exists), full English i18n.
