#!/bin/sh
# Proves the latest backup restores: creates a throwaway database, restores into it,
# compares row counts with the live database and drops it. Needs a role that can CREATE
# DATABASE (the postgres superuser): PGUSER/PGPASSWORD of the admin for this script.
set -eu
live="${PGDATABASE:-finance}"
scratch="finapp_restore_check_$(date +%s)"
tables="tenants users entities memberships accounts categories transactions splits audit_log"

cleanup() { psql -q -d postgres -c "DROP DATABASE IF EXISTS \"$scratch\" WITH (FORCE)" >/dev/null; }
trap cleanup EXIT

psql -q -d postgres -c "CREATE DATABASE \"$scratch\" OWNER finance_owner"
psql -q -d "$scratch" -c "ALTER SCHEMA public OWNER TO finance_owner"
restore.sh "$scratch" latest

status=0
for t in $tables; do
  a=$(psql -Atq -d "$live" -c "SELECT count(*) FROM $t")
  b=$(psql -Atq -d "$scratch" -c "SELECT count(*) FROM $t")
  printf '%-14s live=%-6s restored=%-6s\n' "$t" "$a" "$b"
  # audit_log keeps growing on the live side; it may only be ahead.
  if [ "$t" = audit_log ]; then [ "$b" -le "$a" ] || status=1; else [ "$a" = "$b" ] || status=1; fi
done
rls=$(psql -Atq -d "$scratch" -c "SELECT count(*) FROM pg_class WHERE relrowsecurity AND relnamespace = 'public'::regnamespace")
echo "tables with RLS in restored copy: $rls"
[ "$rls" -gt 0 ] || status=1
grants=$(psql -Atq -d "$scratch" -c "SELECT has_table_privilege('finance_api', 'accounts', 'SELECT') AND NOT has_column_privilege('finance_api', 'sessions', 'token_hash', 'SELECT')")
echo "finance_api grants restored (and secrets still hidden): $grants"
[ "$grants" = t ] || status=1
[ "$status" -eq 0 ] && echo "restore check OK" || echo "restore check FAILED" >&2
exit "$status"
