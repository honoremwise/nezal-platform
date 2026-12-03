#!/bin/sh
# Back up every Nezal database: one compressed dump per database plus its roles, checked after writing.
#
#   DATABASES="identity pos hr desk campus tasks projects finance"   which databases (default: all of them)
#   <NAME>_DB_HOST                where each one runs (default: <name>-db, as in compose.yml)
#   <NAME>_DB_PASSWORD            its password (the same values as in .env)
#   BACKUP_DIR=/backups           where dumps go, one folder per database
#   BACKUP_KEEP_DAYS=14           older dumps are deleted
#
# A dump is only kept when pg_restore can read it back; a failed run exits non-zero and keeps the older dumps.
# Copy BACKUP_DIR to another machine or cloud storage as well: a backup on the same disk is not enough.
set -eu
export PGOPTIONS='-c client_min_messages=warning'

DATABASES="${DATABASES:-identity pos hr desk campus tasks projects finance}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
KEEP="${BACKUP_KEEP_DAYS:-14}"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
failed=0

for name in $DATABASES; do
    upper="$(echo "$name" | tr '[:lower:]' '[:upper:]')"
    host="$(printenv "${upper}_DB_HOST" || echo "${name}-db")"
    password="$(printenv "${upper}_DB_PASSWORD" || true)"
    if [ -z "$password" ]; then
        echo "backup: ${upper}_DB_PASSWORD is not set, skipping $name" >&2
        failed=1
        continue
    fi
    dir="$BACKUP_DIR/$name"
    mkdir -p "$dir"
    file="$dir/$name-$STAMP.dump"
    export PGPASSWORD="$password"
    # Roles (for example hr_app, which row-level security uses) live outside the database: keep them too.
    if ! pg_dumpall -h "$host" -U "$name" --roles-only --no-role-passwords > "$file.roles.sql.tmp" \
       || ! pg_dump -h "$host" -U "$name" -d "$name" --format=custom --compress=6 --file="$file.tmp" \
       || ! pg_restore --list "$file.tmp" > /dev/null; then
        echo "backup: $name FAILED" >&2
        rm -f "$file.tmp" "$file.roles.sql.tmp"
        failed=1
        continue
    fi
    mv "$file.roles.sql.tmp" "$file.roles.sql"
    mv "$file.tmp" "$file"
    (cd "$dir" && sha256sum "$(basename "$file")" > "$(basename "$file").sha256")
    echo "backup: $name -> $file ($(du -h "$file" | cut -f1))"
    find "$dir" -name "$name-*.dump*" -mtime "+$KEEP" -delete
done
unset PGPASSWORD
exit "$failed"
