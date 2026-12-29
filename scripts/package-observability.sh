#!/usr/bin/env bash
# Package the exact committed configuration, excluding secret env files.
set -euo pipefail

if [[ $# != 1 ]]; then
    printf 'usage: %s <archive.tar.gz>\n' "$0" >&2
    exit 2
fi

archive=$1
paths=()
while IFS= read -r -d '' path; do
    if [[ "/$path/" == */.env/* || "/$path/" == */.env.*/* ]]; then
        # Only the example file itself is permitted, never an env directory.
        [[ ${path##*/} == .env.example ]] || continue
        parent=${path%/*}
        if [[ "/$parent/" == */.env/* || "/$parent/" == */.env.*/* ]]; then
            continue
        fi
    fi
    paths+=("$path")
done < <(git ls-tree -rz --name-only -r HEAD -- deploy/observability deploy/uptime-kuma)

if ((${#paths[@]} == 0)); then
    printf 'No tracked observability files to package\n' >&2
    exit 1
fi

git archive --format=tar HEAD -- "${paths[@]}" | gzip -n > "$archive"
bash scripts/deploy-observability.sh --check-archive < "$archive"
