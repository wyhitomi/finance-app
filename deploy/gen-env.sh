#!/bin/sh
# Creates deploy/.env from .env.example with random secrets (idempotent: never overwrites).
set -eu
cd "$(dirname "$0")"
if [ -f .env ]; then echo "deploy/.env already exists"; exit 0; fi
rand() { python3 -c "import secrets;print(secrets.token_urlsafe(24))"; }
key=$(python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
sed -e "s|change-me-postgres|$(rand)|" \
    -e "s|change-me-owner|$(rand)|" \
    -e "s|change-me-api|$(rand)|" \
    -e "s|change-me-minio|$(rand)|" \
    -e "s|change-me-restic|$(rand)|" \
    -e "s|change-me-encryption-key|$key|" \
    .env.example > .env
chmod 600 .env
echo "deploy/.env created with random secrets"
