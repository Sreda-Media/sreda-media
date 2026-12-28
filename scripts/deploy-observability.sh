#!/usr/bin/env bash
# Root-owned entry point. The SSH identity may invoke it through exact no-arg sudo.
set -euo pipefail

if [[ -n ${SSH_ORIGINAL_COMMAND:-} ]]; then
    printf 'observability: remote command arguments are forbidden\n' >&2
    exit 1
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 -I "$script_dir/observability_release.py" "$@"
