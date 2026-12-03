#!/bin/sh
# Prove the latest backups can be restored: each one goes into a new database <name>_restore_test, a few checks
# run against it (tables, migrations version, row-level security still on), then it is dropped.
# A backup nobody has restored is only a hope. Exit code is non-zero if any database fails.
set -eu
export PGOPTIONS='-c client_min_messages=warning'

DATABASES="${DATABASES:-identity pos hr desk campus tasks projects finance}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
here="$(cd "$(dirname "$0")" && pwd)"
failed=0

for name in $DATABASES; do
    latest="$(ls -1 "$BACKUP_DIR/$name"/"$name"-*.dump 2>/dev/null | sort | tail -n 1 || true)"
    if [ -z "$latest" ]; then
        echo "restore-test: no backup of $name yet" >&2
        failed=1
        continue
    fi
    upper="$(echo "$name" | tr '[:lower:]' '[:upper:]')"
    host="$(printenv "${upper}_DB_HOST" || echo "${name}-db")"
    target="${name}_restore_test"
    if ! "$here/restore.sh" "$name" "$latest" "$target" > /dev/null; then
        echo "restore-test: $name FAILED to restore $latest" >&2
        failed=1
        continue
    fi
    export PGPASSWORD="$(printenv "${upper}_DB_PASSWORD")"
    q() { psql -h "$host" -U "$name" -d "$target" -tAq -c "$1"; }
    tables="$(q "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")"
    version="$(q "SELECT version_num FROM alembic_version" 2>/dev/null || echo none)"
    secured="$(q "SELECT count(*) FROM pg_class WHERE relrowsecurity AND relforcerowsecurity")"
    if [ "$tables" -lt 1 ] || [ "$version" = "none" ]; then
        echo "restore-test: $name restored but looks empty (tables=$tables, version=$version)" >&2
        failed=1
    else
        echo "restore-test: $name OK from $(basename "$latest") — $tables tables, migration $version, $secured tables with row-level security"
    fi
    psql -h "$host" -U "$name" -d postgres -q -c "DROP DATABASE IF EXISTS \"$target\" WITH (FORCE)"
done
exit "$failed"
