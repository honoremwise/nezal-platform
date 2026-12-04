# Running Nezal: backups, monitoring, staging and tests

## Backups

The `backup` service (in `compose.yml`) backs up the three databases (identity, POS, HR) once a day and then
restores each backup into a scratch database to prove it works. Dumps go to `./backups/<database>/` (change it
with `BACKUP_PATH`) and are kept for `BACKUP_KEEP_DAYS` days (14 by default). Each dump comes with its
roles (for example `hr_app`, which row-level security needs) and a SHA-256 checksum.

```sh
docker compose up -d backup                     # starts with the rest; first backup two minutes after start
docker compose logs backup                      # "backup: hr -> ..." and "restore-test: hr OK ..."
docker compose run --rm --entrypoint sh backup -c /deploy/backup.sh          # a backup now
docker compose run --rm --entrypoint sh backup -c /deploy/restore-test.sh    # test the latest backups now
```

**Copy `./backups` off the machine** (another server, cloud storage, an external disk), at least daily. A
backup on the same disk as the database is lost with that disk.

### Restoring

1. Stop what uses the database, e.g. for HR: `docker compose stop hr-api hr-reminders`.
2. Restore (this replaces the live HR database):
   ```sh
   docker compose run --rm --entrypoint sh backup -c "/deploy/restore.sh hr /backups/hr/hr-20261119-020000.dump"
   ```
3. Start again: `docker compose up -d hr-api hr-reminders`. Migrations newer than the backup run on start.

To look inside a backup without touching the live data, give a third argument (a new database name):
`/deploy/restore.sh hr /backups/hr/<file>.dump hr_check`, then drop `hr_check` when done.

GitHub runs a full backup and restore test on every push (`.github/workflows/e2e.yml`).

## Error monitoring

Each service can send its errors to [Sentry](https://sentry.io) or a self-hosted, Sentry-compatible
[GlitchTip](https://glitchtip.com). Create a project per service and put its address (DSN) in `.env`:

```
NEZAL_ENVIRONMENT=production
IDENTITY_SENTRY_DSN=https://...
POS_SENTRY_DSN=https://...
HR_SENTRY_DSN=https://...
```

Empty means off. Nothing personal is sent: no cookies, headers, query strings, request bodies, user details or
variable values, only the error, the code where it happened and the path that was called.

Health checks: `account.<domain>/healthz`, `pos.<business>.<domain>/api/health` and
`hr.<business>.<domain>/api/health` answer 200 only when the service and its database work (503 otherwise).
Docker restarts nothing by itself, but `docker compose ps` shows `unhealthy`; point an uptime monitor
(UptimeRobot, Better Stack, Uptime Kuma...) at these addresses to be told when one goes down.

**One address for all of them:** `https://account.<domain>/status.json` checks every application from inside the
platform and answers 503 when one does not answer; `https://account.<domain>/status` is the same for people. Point the
uptime monitor at `/status.json` every minute; the incident procedure is in `docs/business/incidents-and-breaches.md`.

## Staging

A second, separate copy for trying a release before production: its own containers, volumes, secrets and
domain, on the same machine or another one.

```sh
cp .env.example .env.staging          # new values for every secret and password; NEZAL_ENVIRONMENT=staging
                                      # NEZAL_DOMAIN=staging.<your domain>; STAGING_HTTP_PORT=8080 if shared
docker compose -p nezal-staging --env-file .env.staging -f compose.yml -f compose.staging.yml up -d --build
```

Release routine: push to `main` → GitHub checks pass → `git pull` on staging and run the command above → try
the changed screens → then the same on production.

Never copy production data (real people, pay, identity numbers) into staging. Create test companies there
by hand instead.

## Tests

- Each service's own tests run on every push that touches it (`.github/workflows/<service>.yml`), with the
  migration checks (upgrade, `alembic check`, downgrade and upgrade again).
- End-to-end (`e2e/`, workflow `e2e.yml`): the whole platform with docker compose, demo data, backup and
  restore of every database, then a real browser signs in (password and emailed code) as the HR manager, the
  owner and an employee, makes and approves a payroll, downloads payslips, the payment file and the journal,
  and checks an employee can only see their own data. See `e2e/README.md` to run them on your machine.
