#!/usr/bin/env bash
# Изолированная репетиция backup -> snapshots -> restore на синтетике (issue #70).
# Не требует БД, сети и реального хранилища. Если restic нет — честный SKIP.
set -euo pipefail

log() { printf '[restic-drill] %s\n' "$*"; }
skip() { printf '[restic-drill] SKIP: %s\n' "$*" >&2; exit 3; }
fail() { printf '[restic-drill] FAIL: %s\n' "$*" >&2; exit 1; }

command -v restic >/dev/null 2>&1 || skip "restic не установлен"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
export RESTIC_REPOSITORY="$WORK/repo"
export RESTIC_PASSWORD="drill-only-not-a-secret"

mkdir -p "$WORK/source/media" "$WORK/restore"
printf 'synthetic dump\n' > "$WORK/source/sreda.dump"
printf 'synthetic media\n' > "$WORK/source/media/example.txt"

restic init >/dev/null 2>&1 || fail "restic init"
restic backup "$WORK/source" --tag sreda-drill >/dev/null || fail "restic backup"
COUNT="$(restic snapshots --json | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')"
[ "$COUNT" -ge 1 ] || fail "snapshot не создан"
restic restore latest --target "$WORK/restore" >/dev/null || fail "restic restore"

[ -f "$WORK/restore/source/sreda.dump" ] || fail "дамп не восстановлен"
[ -f "$WORK/restore/source/media/example.txt" ] || fail "медиа не восстановлено"
diff -q "$WORK/source/sreda.dump" "$WORK/restore/source/sreda.dump" >/dev/null || fail "дамп отличается"
diff -q "$WORK/source/media/example.txt" "$WORK/restore/source/media/example.txt" >/dev/null || fail "медиа отличается"

restic forget --prune --keep-last 1 >/dev/null || fail "restic forget --prune"
log "PASS: backup -> snapshots -> restore -> forget в изолированном хранилище"
