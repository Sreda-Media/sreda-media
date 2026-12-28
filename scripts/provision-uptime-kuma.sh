#!/usr/bin/env bash
# Декларативная синхронизация мониторов Uptime Kuma (issue #14).
# Без --apply изменения не записываются; для VPS приёмник вызывает --apply.
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
repo_root="$(cd -- "$script_dir/.." && pwd -P)"
monitors="$repo_root/deploy/uptime-kuma/monitors.json"
mode="dry-run"

usage() {
    printf 'usage: %s [--validate <monitors.json> | --dry-run | --apply] [monitors.json]\n' "$0" >&2
    exit 2
}

if (($# > 0)); then
    case "$1" in
        --validate)
            (($# == 2)) || usage
            [[ -f "$2" ]] || { printf '[kuma] нет %s\n' "$2" >&2; exit 1; }
            python3 "$script_dir/sync-uptime-kuma.py" --validate-only "$2"
            exit 0
            ;;
        --dry-run)
            shift
            mode="dry-run"
            ;;
        --apply)
            shift
            mode="apply"
            ;;
        --*)
            usage
            ;;
    esac
fi
if (($# > 1)); then
    usage
fi
if (($# == 1)); then
    monitors="$1"
fi
[[ -f "$monitors" ]] || { printf '[kuma] нет %s\n' "$monitors" >&2; exit 1; }

if [[ -x "$script_dir/kuma-venv/bin/python" ]]; then
    python="$script_dir/kuma-venv/bin/python"
elif [[ -n "${KUMA_SYNC_PYTHON:-}" ]]; then
    python="$KUMA_SYNC_PYTHON"
else
    python="$(command -v python3)"
fi

if [[ "$mode" == "apply" ]]; then
    exec "$python" "$script_dir/sync-uptime-kuma.py" --apply "$monitors"
fi
exec "$python" "$script_dir/sync-uptime-kuma.py" --dry-run "$monitors"
