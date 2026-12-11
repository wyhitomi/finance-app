# Developer entry points. Run `make help` for a list.
SHELL := /bin/bash
COMPOSE := docker compose --env-file deploy/.env -f deploy/compose.yaml -f deploy/compose.dev.yaml
BACKEND := cd backend &&
FRONTEND := cd frontend &&

.DEFAULT_GOAL := help

.PHONY: help
help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

.PHONY: install
install: ## Install backend and frontend dependencies
	$(BACKEND) uv sync
	$(FRONTEND) npm ci

.PHONY: env
env: ## Create deploy/.env with random secrets (if missing)
	@sh deploy/gen-env.sh

.PHONY: dev
dev: env ## Start the full stack (HTTPS at https://financas.localhost)
	$(COMPOSE) up --build -d --wait
	@echo "Open https://financas.localhost"

.PHONY: trust
trust: ## Export Caddy's local root CA to deploy/caddy-root.crt (import it in your OS/browser)
	$(COMPOSE) cp caddy:/data/caddy/pki/authorities/local/root.crt deploy/caddy-root.crt
	@echo "Import deploy/caddy-root.crt as a trusted root CA (see README)."

.PHONY: ps
ps: ## Show service status and health
	$(COMPOSE) ps

.PHONY: down
down: ## Stop the stack
	$(COMPOSE) down

.PHONY: logs
logs: ## Follow stack logs
	$(COMPOSE) logs -f

.PHONY: migrate
migrate: ## Apply database migrations (as finance_owner)
	$(COMPOSE) run --rm migrate

.PHONY: seed
seed: ## Load fictitious dev data and print passkey enrollment links
	$(COMPOSE) run --rm migrate python -m app.cli seed

.PHONY: invite
invite: ## One-time passkey enrollment link for a user: make invite EMAIL=wagner@example.test
	@test -n "$(EMAIL)" || (echo "usage: make invite EMAIL=..." && exit 1)
	$(COMPOSE) run --rm migrate python -m app.cli enroll "$(EMAIL)"

.PHONY: backup
backup: ## Run one encrypted backup now (pg_dump | restic -> S3)
	$(COMPOSE) --profile ops run --rm --no-deps backup backup.sh

.PHONY: backup-up
backup-up: ## Start the scheduled backup service (every BACKUP_INTERVAL_HOURS)
	$(COMPOSE) --profile ops up -d backup

.PHONY: restore-check
restore-check: ## Restore the latest backup into a throwaway database and compare counts
	. deploy/.env && $(COMPOSE) --profile ops run --rm --no-deps \
	  -e PGUSER=postgres -e PGPASSWORD="$$POSTGRES_PASSWORD" backup restore-check.sh

.PHONY: lint
lint: ## Lint and format-check backend and frontend
	$(BACKEND) uv run ruff check . && uv run ruff format --check .
	$(FRONTEND) npm run lint && npm run format:check && npm run i18n:check

.PHONY: typecheck
typecheck: ## Static type checks
	$(BACKEND) uv run mypy app tests
	$(FRONTEND) npm run typecheck

.PHONY: test
test: ## Run all tests (uses testcontainers unless TEST_DATABASE_URL is set)
	$(BACKEND) uv run pytest
	$(FRONTEND) npm test

.PHONY: test-isolation
test-isolation: ## RLS isolation acceptance tests only (M1)
	$(BACKEND) uv run pytest -v tests/isolation tests/integration/test_rls_basics.py

.PHONY: check
check: lint typecheck test ## Lint + types + tests

.PHONY: fmt
fmt: ## Auto-format code
	$(BACKEND) uv run ruff format . && uv run ruff check --fix .
	$(FRONTEND) npm run format
