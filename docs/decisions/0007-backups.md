# 0007 — Backups

- Status: accepted
- Date: 2026-12-11

## Decision
- Logical backups with `pg_dump --format=custom` (as `finance_owner`, which bypasses RLS because
  RLS is not FORCEd) streamed into **restic** (`--stdin`): client-side encryption, dedup,
  retention (7 daily, 4 weekly, 12 monthly) and S3 support in one tool.
- Default repository is the local MinIO so the flow works out of the box; production should set
  `RESTIC_REPOSITORY` to an off-site bucket. `RESTIC_PASSWORD` must be stored off the server.
- Dumps keep ownership and grants (restore as a superuser); roles are cluster-wide and are
  created by `roles.sql` on the target.
- `restore-check.sh` restores into a throwaway database and compares row counts, RLS flags and
  API grants; CI runs it on every build so a broken backup is noticed immediately.
- restic and MinIO are compiled from their official Go modules (see ADR 0002).

## Consequences
- Point-in-time recovery (WAL archiving) is not covered; RPO equals the backup interval.
