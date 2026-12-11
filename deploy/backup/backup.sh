#!/bin/sh
# Encrypted, deduplicated backup of the database to S3 with restic.
#   pg_dump (custom format, as the table owner) | restic backup --stdin
# Required env: PGHOST PGDATABASE PGUSER PGPASSWORD RESTIC_REPOSITORY RESTIC_PASSWORD
#               AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
# Retention (override with env): 7 daily, 4 weekly, 12 monthly.
set -eu

: "${PGHOST:?}" "${PGDATABASE:?}" "${PGUSER:?}" "${RESTIC_REPOSITORY:?}" "${RESTIC_PASSWORD:?}"

# Idempotent init (restic creates the bucket if needed; an existing repo is fine).
if ! restic init >/tmp/restic-init.log 2>&1; then
  if ! grep -qi "already" /tmp/restic-init.log; then
    cat /tmp/restic-init.log >&2
    exit 1
  fi
fi

echo "dumping $PGDATABASE from $PGHOST"
pg_dump --format=custom --compress=0 \
  | restic backup --stdin --stdin-filename "$PGDATABASE.dump" --tag finapp --tag postgres --host finapp

restic forget --tag finapp --host finapp --prune \
  --keep-daily "${KEEP_DAILY:-7}" --keep-weekly "${KEEP_WEEKLY:-4}" --keep-monthly "${KEEP_MONTHLY:-12}"

restic snapshots --tag finapp --latest 1
date +%s > /tmp/last-success
echo "backup OK"
