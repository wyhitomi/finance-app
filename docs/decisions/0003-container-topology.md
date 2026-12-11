# 0003 — Container topology

- Status: accepted
- Date: 2026-12-11

## Decision
- One backend image runs `api`, `worker` (Procrastinate) and `mcp` (stub); the command differs.
- A one-shot `migrate` service runs `alembic upgrade head` as `finance_owner`; `api` and `worker`
  start only after it exits successfully. It has no healthcheck because it is not long-running.
- The `edge` image is Caddy plus the built PWA. In development (`compose.dev.yaml`) Caddy proxies
  to a Vite dev server instead, and the API runs with `--reload`.
- Two networks: `edge` (Caddy, published 80/443) and `internal` (`internal: true`, no internet).
  Postgres and MinIO live only on `internal` and publish no ports.
- All containers: non-root, `read_only` root filesystem with `tmpfs` where needed,
  `cap_drop: ALL` (Caddy gets back only `NET_BIND_SERVICE`), `no-new-privileges`.
- Local HTTPS uses Caddy's internal CA on `financas.localhost` (`make trust` exports the root
  certificate). Passkeys need a trusted secure context, so the root must be imported.
- Migrations use psycopg (sync) because asyncpg rejects multi-statement scripts.
