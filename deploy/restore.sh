#!/bin/sh
# Restore one Nezal database from a dump made by backup.sh.
#
#   deploy/restore.sh <name> <dump file> [target database]
#
# Without a target, the live database <name> is REPLACED (stop the services that use it first:
#   docker compose stop hr-api hr-reminders). With a target (e.g. hr_check) a new database is made beside it,
# which is how the restore test works. Uses the same <NAME>_DB_HOST / <NAME>_DB_PASSWORD as backup.sh.
set -eu
export PGOPTIONS='-c client_min_messages=warning'

name="${1:?usage: restore.sh <name> <dump file> [target database]}"
file="${2:?usage: restore.sh <name> <dump file> [target database]}"
target="${3:-$name}"
upper="$(echo "$name" | tr '[:lower:]' '[:upper:]')"
host="$(printenv "${upper}_DB_HOST" || echo "${name}-db")"
export PGPASSWORD="$(printenv "${upper}_DB_PASSWORD")"

if [ -f "$file.sha256" ]; then
    (cd "$(dirname "$file")" && sha256sum -c "$(basename "$file").sha256" > /dev/null) || { echo "restore: $file is damaged" >&2; exit 1; }
fi
psql_() { psql -h "$host" -U "$name" -v ON_ERROR_STOP=1 -q "$@"; }

# Roles first (those already there are left as they are).
if [ -f "$file.roles.sql" ]; then
    grep -E '^(CREATE ROLE|ALTER ROLE|GRANT) ' "$file.roles.sql" | grep -v "ROLE $name[; ]" | grep -v "ROLE postgres[; ]" | while IFS= read -r line; do
        psql -h "$host" -U "$name" -d postgres -q -c "$line" > /dev/null 2>&1 || true
    done
fi

psql_ -d postgres -c "DROP DATABASE IF EXISTS \"$target\" WITH (FORCE)"
psql_ -d postgres -c "CREATE DATABASE \"$target\" OWNER \"$name\""
pg_restore -h "$host" -U "$name" -d "$target" --exit-on-error "$file"
echo "restore: $file -> $target"
