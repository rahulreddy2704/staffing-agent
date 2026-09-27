#!/bin/bash
# Runs once, when the Postgres container starts with an empty data volume (and in CI).
# Creates the role the API and worker connect as. It is neither superuser nor table owner,
# so row-level security applies to it. Migrations run as $POSTGRES_USER, the table owner.
# No `set -u`: the Postgres entrypoint may source this file into its own shell.
set -eo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set app_user="${APP_DB_USER:-staffpilot_app}" \
  --set app_password="${APP_DB_PASSWORD:-staffpilot_app}" <<'SQL'
SELECT format(
  'CREATE ROLE %I LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE',
  :'app_user', :'app_password'
)
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user') \gexec
SQL
