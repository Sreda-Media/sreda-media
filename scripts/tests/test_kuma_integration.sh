#!/usr/bin/env bash
# Integration test against an isolated Uptime Kuma container of the pinned version.
set -euo pipefail

cd "$(dirname -- "$0")/../.." || exit 1

image="louislam/uptime-kuma:1.23.16@sha256:431fee3be822b04861cf0e35daf4beef6b7cb37391c5f26c3ad6e12ce280fe18"
if ! command -v docker >/dev/null 2>&1; then
    printf 'kuma integration: docker is required\n' >&2
    exit 1
fi

container="sreda-kuma-integration-$$"
cleanup() {
    docker rm -f "$container" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker run -d --rm --name "$container" \
    -e UPTIME_KUMA_DISABLE_STATS=1 \
    -p 127.0.0.1::3001 "$image" >/dev/null
port="$(docker port "$container" 3001/tcp | head -n 1 | sed 's/.*://')"
if [[ ! "$port" =~ ^[0-9]+$ ]]; then
    printf 'kuma integration: cannot determine published port\n' >&2
    exit 1
fi
for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:$port/" >/dev/null 2>&1; then
        break
    fi
    sleep 2
done
curl -fsS "http://127.0.0.1:$port/" >/dev/null

uv run --no-project \
    --with python-socketio==5.20.0 \
    --with requests==2.34.2 \
    --with PyYAML==6.0.4 \
    python scripts/tests/kuma_integration.py "$port"
