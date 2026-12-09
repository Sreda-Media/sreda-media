#!/usr/bin/env bash
# Восстановление из Restic в изолированный каталог (issue #70).
# По умолчанию DRY_RUN=1; реальный перенос только при CONFIRM=1.
set -euo pipefail

log() { printf '[restic-restore] %s\n' "$*"; }
fail() { printf '[restic-restore] ОШИБКА: %s\n' "$*" >&2; exit 1; }

: "${RESTIC_REPOSITORY:?set RESTIC_REPOSITORY}"
: "${RESTIC_PASSWORD:?set RESTIC_PASSWORD}"
SNAPSHOT="${RESTIC_SNAPSHOT:-latest}"
TARGET="${RESTORE_TARGET:?set RESTORE_TARGET}"
DRY="${DRY_RUN:-1}"
CONFIRM="${CONFIRM:-0}"

[ "$DRY" = "1" ] || command -v restic >/dev/null 2>&1 || fail "restic не найден"

case "$TARGET" in
    ""|"/"|"/etc"|"/var"|"/srv"|"/srv/sreda") fail "небезопасный RESTORE_TARGET: $TARGET" ;;
esac

if [ "$DRY" = "1" ]; then
    log "dry-run: restic restore $SNAPSHOT -> $TARGET"
    log "dry-run: проверить pg_restore --list и структуру media"
    exit 0
fi

mkdir -p "$TARGET"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

log "restic restore $SNAPSHOT"
restic restore "$SNAPSHOT" --target "$WORK"

DUMP="$(find "$WORK" -type f -name '*.dump' -print -quit)"
[ -n "$DUMP" ] || fail "дамп в snapshot не найден"
command -v pg_restore >/dev/null 2>&1 || fail "pg_restore не найден"
pg_restore --list "$DUMP" >/dev/null || fail "дамп повреждён"

if [ "$CONFIRM" != "1" ]; then
    log "проверка пройдена; CONFIRM=1 не задан, в целевой каталог ничего не переносится"
    exit 0
fi

log "перенос в $TARGET"
mkdir -p "$TARGET/db" "$TARGET/media"
cp "$DUMP" "$TARGET/db/latest.dump"
MEDIA_SRC="$(find "$WORK" -type d -name media -print -quit)"
if [ -n "$MEDIA_SRC" ]; then
    mkdir -p "$TARGET/media"
    cp -a "$MEDIA_SRC/." "$TARGET/media/"
fi
log "restore finished"
