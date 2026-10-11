#!/usr/bin/env bash
# Back up the database: pg_dump | gzip into BACKUP_DIR (default ./backups), one dated file.
#
#   scripts/backup_db.sh                    # from the repo root on the server, next to .env
#
# Uses DATABASE_ADMIN_URL from the environment, or else from ./.env (the owner connection, so
# every table, grant and policy is dumped). pg_dump runs in a Postgres container (PG_IMAGE),
# so the server needs only Docker. If BACKUP_UPLOAD_URI is set (e.g. s3://bucket/staffpilot/),
# the file is also copied there with the AWS CLI (AWS_* variables configure it; for R2 or
# MinIO set AWS_ENDPOINT_URL). Run it daily from cron.
#
# Restore into an empty database (the app role must exist; see README "Production"):
#   gunzip -c backups/staffpilot-<stamp>.sql.gz | docker run --rm -i --network host \
#     postgres:17-alpine psql --set ON_ERROR_STOP=1 "<owner URL without +psycopg>"
set -euo pipefail
umask 077 # the dump holds every candidate's data

url="${DATABASE_ADMIN_URL:-$(sed -n 's/^DATABASE_ADMIN_URL=//p' .env 2>/dev/null | tail -n 1)}"
url="${url%\"}"
url="${url#\"}"
if [ -z "$url" ]; then
  echo "DATABASE_ADMIN_URL is not set (nor in ./.env)" >&2
  exit 1
fi
url=$(printf '%s' "$url" | sed 's/^postgresql+psycopg:/postgresql:/')
dir="${BACKUP_DIR:-./backups}"
file="$dir/staffpilot-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
mkdir -p "$dir"

docker run --rm --network host "${PG_IMAGE:-postgres:17-alpine}" pg_dump "$url" | gzip > "$file"
echo "wrote $file"

if [ -n "${BACKUP_UPLOAD_URI:-}" ]; then
  aws s3 cp "$file" "$BACKUP_UPLOAD_URI"
  echo "uploaded to $BACKUP_UPLOAD_URI"
fi
