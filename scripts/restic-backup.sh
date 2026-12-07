#!/usr/bin/env bash
# Restic-бэкап PostgreSQL и медиа (issue #70). Не включает деплой и алерты.
# Секреты только из окружения: RESTIC_REPOSITORY, RESTIC_PASSWORD,
# POSTGRES_* / PGPASSWORD. DRY_RUN=1 только печатает план.
set -euo pipefail

log() { printf '[restic-backup] %s\n' "$*"; }
fail() { printf '[restic-backup] ОШИБКА: %s\n' "$*" >&2; exit 1; }

DRY="${DRY_RUN:-0}"
[ "$DRY" = "1" ] || command -v restic >/dev/null 2>&1 || fail "restic не найден"
[ "$DRY" = "1" ] || command -v pg_dump >/dev/null 2>&1 || fail "pg_dump не найден"

: "${RESTIC_REPOSITORY:?set RESTIC_REPOSITORY}"
: "${RESTIC_PASSWORD:?set RESTIC_PASSWORD}"
DB="${POSTGRES_DB:?set POSTGRES_DB}"
USER="${POSTGRES_USER:?set POSTGRES_USER}"
HOST="${POSTGRES_HOST:-127.0.0.1}"
PORT="${POSTGRES_PORT:-5432}"
MEDIA="${MEDIA_DIR:-/srv/sreda/media}"
KEEP_DAILY="${RESTIC_KEEP_DAILY:-7}"
KEEP_WEEKLY="${RESTIC_KEEP_WEEKLY:-4}"
KEEP_MONTHLY="${RESTIC_KEEP_MONTHLY:-6}"

[ "$DRY" = "1" ] || [ -d "$MEDIA" ] || fail "нет каталога медиа: $MEDIA"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
DUMP="$WORK/$DB.dump"

if [ "$DRY" = "1" ]; then
    log "dry-run: pg_dump $DB@$HOST:$PORT -> $DUMP"
    log "dry-run: restic backup $DUMP $MEDIA"
    log "dry-run: restic forget --prune keep-daily=$KEEP_DAILY keep-weekly=$KEEP_WEEKLY keep-monthly=$KEEP_MONTHLY"
    exit 0
fi

log "дамп PostgreSQL $DB@$HOST:$PORT"
PGPASSWORD="${POSTGRES_PASSWORD:-${PGPASSWORD:-}}" \
    pg_dump --format=custom --no-owner --no-privileges \
    --host="$HOST" --port="$PORT" --username="$USER" "$DB" > "$DUMP.partial"
[ -s "$DUMP.partial" ] || fail "дамп пуст"
mv "$DUMP.partial" "$DUMP"

log "restic backup"
restic backup "$DUMP" "$MEDIA" --tag sreda --tag postgres

log "ротация snapshot"
restic forget --prune \
    --keep-daily "$KEEP_DAILY" \
    --keep-weekly "$KEEP_WEEKLY" \
    --keep-monthly "$KEEP_MONTHLY"

log "backup finished"
