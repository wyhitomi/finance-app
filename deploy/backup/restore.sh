#!/bin/sh
# Restores a restic snapshot into a database.
#   restore.sh <target-database> [snapshot-id|latest]
# The target must be empty (create it first). Restoring over the live database requires
# ALLOW_RESTORE_OVER_LIVE=yes, on purpose.
# Roles (finance_owner, finance_api) are cluster-wide and are not part of the dump: they must
# exist on the target server. Run as a superuser so ownership and grants are restored.
set -eu
target="${1:?usage: restore.sh <target-database> [snapshot]}"
snapshot="${2:-latest}"

if [ "$target" = "${PGDATABASE:-finance}" ] && [ "${ALLOW_RESTORE_OVER_LIVE:-no}" != "yes" ]; then
  echo "refusing to restore over the live database '$target' (set ALLOW_RESTORE_OVER_LIVE=yes)" >&2
  exit 2
fi

echo "restoring snapshot $snapshot into $target"
restic dump --tag finapp "$snapshot" "/${PGDATABASE:-finance}.dump" \
  | pg_restore --dbname "$target" --exit-on-error
echo "restore OK"
