#!/usr/bin/env bash
# Однократный нагрузочный smoke через Grafana k6 (issue #71).
# Не запускается в CI и не оставляет фоновых процессов.
set -euo pipefail

log() { printf '[run-k6] %s\n' "$*"; }
skip() { printf '[run-k6] SKIP: %s\n' "$*" >&2; exit 3; }
fail() { printf '[run-k6] FAIL: %s\n' "$*" >&2; exit 1; }

SCENARIO="${1:-}"
case "$SCENARIO" in
    site) SCRIPT="deploy/k6/site.js" ;;
    cms-api) SCRIPT="deploy/k6/cms-api.js" ;;
    *) fail "scenario должен быть site или cms-api" ;;
esac

[ -f "$SCRIPT" ] || fail "нет сценария: $SCRIPT"

if [ "${DRY_RUN:-0}" = "1" ]; then
    log "dry-run: k6 run $SCRIPT"
    exit 0
fi

command -v k6 >/dev/null 2>&1 || skip "k6 не установлен"

log "k6 run $SCRIPT"
k6 run "$SCRIPT"
