#!/usr/bin/env bash
set -euo pipefail

release_dir=$(realpath "${1:?Pass a prepared release directory}")
origin=${2:?Pass the HTTPS staging origin}
edge=${3:---behind-nginx}
stage_dir="$HOME/sreda-cms-staging"
env_file="$stage_dir/.env"
[[ "$release_dir" == "$stage_dir/releases/"* ]] || exit 2
[[ "$origin" =~ ^https://[a-z0-9][a-z0-9.-]+$ ]] || exit 2
case "$edge" in
  --behind-nginx|--behind-cloudflare-tunnel|--behind-https-tunnel) ;;
  *) exit 2 ;;
esac

mkdir -p "$stage_dir/backups"
exec 9>"$stage_dir/deploy.lock"
flock -n 9

if [[ ! -f "$env_file" ]]; then
  # The fixture contains synthetic settings. Generate unique secrets on the host.
  (
    umask 077
    python3 - "$release_dir/apps/cms-api/.env.deploy-check" "$env_file" <<'PY'
import secrets
import sys
from pathlib import Path

fixture = Path(sys.argv[1]).read_text().splitlines()
secrets_by_name = {
    "DJANGO_SECRET_KEY": secrets.token_hex(40),
    "POSTGRES_PASSWORD": secrets.token_hex(32),
}
with Path(sys.argv[2]).open("x") as output:
    for line in fixture:
        key, _, _ = line.partition("=")
        output.write(f"{key}={secrets_by_name[key]}\n" if key in secrets_by_name else f"{line}\n")
PY
  )
fi

# Добавить новые секреты Compose и для уже настроенных стендов.
for name in GLITCHTIP_DB_PASSWORD GLITCHTIP_SECRET_KEY CMS_THROTTLE_REDIS_PASSWORD; do
  if ! grep -q "^${name}=" "$env_file"; then
    printf '%s=%s\n' "$name" "$(python3 -c 'import secrets; print(secrets.token_hex(24))')" >> "$env_file"
  fi
done

export SREDA_SITE_HOST=${origin#https://}
export SITE_ROOT="$release_dir/staging-assets/site"
export CMS_WEB_ROOT="$release_dir/staging-assets/cms"
export CMS_API_IMAGE="sreda-cms-api:$(basename "$release_dir")"
RELEASE=$(basename "$release_dir")
export CMS_API_ENV_FILE="$stage_dir/$RELEASE.env"
(
  umask 077
  grep -v '^RELEASE=' "$env_file"
  printf 'RELEASE=%s\n' "$RELEASE"
) > "$CMS_API_ENV_FILE"
[[ -s "$SITE_ROOT/index.html" && -s "$CMS_WEB_ROOT/index.html" ]]

host_dir="$release_dir/deploy/host"
python3 "$host_dir/render-cms-caddy.py" "$edge" "$origin" > "$host_dir/Caddyfile.cms"
compose=(docker compose --env-file "$env_file" -p sreda-cms-staging
  -f "$host_dir/docker-compose.prod.yaml" -f "$host_dir/docker-compose.nginx.yaml")

"${compose[@]}" config --quiet
"${compose[@]}" build cms-api
"${compose[@]}" up -d --wait --wait-timeout 90 postgres valkey
(
  umask 077
  "${compose[@]}" exec -T postgres sh -c 'exec pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' \
    > "$stage_dir/backups/$RELEASE.dump"
)
"${compose[@]}" run --rm cms-api python manage.py migrate --noinput
"${compose[@]}" up -d --no-build cms-api caddy
headers=(-H "Host: $SREDA_SITE_HOST" -H 'X-Forwarded-Proto: https')
for _ in {1..30}; do
  if curl -fsS "${headers[@]}" http://127.0.0.1:18080/readyz \
      | python3 -c 'import json, sys; sys.exit(json.load(sys.stdin)["status"] != "ok")'; then
    curl -fsS "${headers[@]}" http://127.0.0.1:18080/cms/login >/dev/null
    curl -fsS "${headers[@]}" http://127.0.0.1:18080/ >/dev/null
    printf 'Staging ready at %s\n' "$origin"
    exit 0
  fi
  sleep 2
done
exit 1
