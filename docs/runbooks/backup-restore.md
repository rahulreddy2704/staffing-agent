# Runbook: back up and restore the database

**When:** daily backups (automatic), a restore after data loss or a bad migration, and a monthly
restore drill. **Who:** the engineer on call, with the owner's approval for any restore into a
live database. **Status:** the restore below has not yet been drilled end to end on the production
stack. Running the drill in "Drill" is the first step before the pilot goes live.

## What is and isn't in a backup

- `scripts/backup_db.sh` writes one gzipped `pg_dump` per run into `BACKUP_DIR` (default
  `./backups`), named by UTC time. Its umask is 077, because the dump holds every candidate's data.
- It is **not** a copy of resume files. Resumes and other uploaded files are in object storage
  (S3 or R2). Turn on bucket versioning and a lifecycle rule for that bucket, and back it up on
  its own schedule.
- Redis is a queue, not a record. Don't restore it. Background tasks that were pending at the
  time of the failure may be lost: re-run the affected source (see
  [source recovery](source-recovery.md)) or re-upload the import.

## Backup (daily)

1. On the VM, confirm the cron entry exists: `0 3 * * * cd /srv/staffpilot && scripts/backup_db.sh`.
2. Set `BACKUP_DIR` and `BACKUP_UPLOAD_URI` in the cron job's environment, not in `.env`. The
   script reads only `DATABASE_ADMIN_URL` from `.env` (the template says the same). For example:
   `0 3 * * * cd /srv/staffpilot && BACKUP_UPLOAD_URI=s3://<bucket>/staffpilot/ scripts/backup_db.sh`.
   Uploads need the AWS CLI installed on the host and `AWS_*` set in that same environment; for
   R2 or MinIO also `AWS_ENDPOINT_URL`. Without the CLI the script writes the local file, then
   fails at the upload step, so cron reports an error.
3. Check the newest file's date and size each morning on the first week, then weekly. A file
   far smaller than the day before means the dump failed silently.

## Restore (to a new, empty database)

Use this when the live database must be replaced or a copy is needed for investigation.

1. Stop writes: `docker compose -f docker-compose.prod.yml stop api worker beat`. Get the owner's
   approval first if this is the live database.
2. Create an empty database with the `vector` extension and the app role already present (the
   role is created in the README's first-deploy step 1). The app role is not created by the dump.
3. Restore, with the owner URL without the `+psycopg` part:
   `gunzip -c backups/<file>.sql.gz | docker run --rm -i --network host postgres:17-alpine psql --set ON_ERROR_STOP=1 "<owner URL>"`.
   `ON_ERROR_STOP` makes the restore stop at the first error. Don't ignore it.
4. Run `docker compose -f docker-compose.prod.yml run --rm migrate` so the schema matches the
   deployed code, then start the services: `docker compose -f docker-compose.prod.yml up -d`.
5. Verify (below) before you point anyone at it.

## Drill (monthly, into a scratch database, never the live one)

1. Take a fresh backup. Create the drill database, using the owner URL with `/postgres` as the
   path: `docker run --rm --network host postgres:17-alpine psql "<owner URL to /postgres>" -c "CREATE DATABASE staffpilot_restore_drill"`.
   Restore the backup into it with the restore command above, pointed at the drill database.
2. Count rows in the restored copy and in the live database on the same day:
   `psql "<URL>" -c "select count(*) from candidates"`, and the same for `agencies`,
   `submissions` and `activities`. The restored copy should be behind only by writes after the
   backup time.
3. Check the trail. Make a copy of `.env` for the drill, with `DATABASE_URL` and
   `DATABASE_ADMIN_URL` set to the drill database, and run the API from it on another port with
   no worker or beat running, so nothing is sent. Sign in and open one submission's trust trail.
   It must show its recorded source, verification and duplicate check. Stop that API afterwards.
4. Record the start and end time and the row counts in the change record (see the key-rotation
   runbook for where that is). The restore time is the
   number to report as the recovery time.
5. Drop the drill database: `psql "<owner URL to /postgres>" -c "DROP DATABASE staffpilot_restore_drill"`.

## Verify after any restore

- `https://<DOMAIN>/api/v1/health/ready` is OK.
- Sign in as an owner. The dashboard counts should match the live figures recorded before the
  incident, allowing for writes made after the backup time.
- A candidate's resume downloads. If it doesn't, the file is missing from object storage: restore
  that bucket's version from its own backup, and tell the owner which resumes are affected.

## Don'ts

- Don't restore over the live database without the owner's written approval.
- Don't copy a dump off the VM except to the agreed bucket. It holds personal data.
- Don't store the dump on a laptop.
