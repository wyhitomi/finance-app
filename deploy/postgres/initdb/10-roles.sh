#!/bin/sh
# Runs once, on an empty data directory (docker-entrypoint-initdb.d).
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v owner_pw="$FINAPP_DB_OWNER_PASSWORD" -v api_pw="$FINAPP_DB_API_PASSWORD" \
  -f /docker-entrypoint-initdb.d/roles.sql
