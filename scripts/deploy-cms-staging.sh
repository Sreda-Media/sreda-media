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

export DOCKER_BUILDKIT=1
export COMPOSE_DOCKER_CLI_BUILD=1
KEEP_RELEASES=${KEEP_RELEASES:-5}

export SREDA_SITE_HOST=${origin#https://}
RELEASE=$(basename "$release_dir")
export CMS_API_IMAGE="sreda-cms-api:$RELEASE"
export CMS_API_ENV_FILE="$stage_dir/$RELEASE.env"
(
  umask 077
  grep -v '^RELEASE=' "$env_file"
  printf 'RELEASE=%s\n' "$RELEASE"
) > "$CMS_API_ENV_FILE"

[[ -s "$release_dir/staging-assets/site/index.html" && -s "$release_dir/staging-assets/cms/index.html" ]]

host_dir="$release_dir/deploy/host"
caddy_dir="$stage_dir/caddy"
site_dir="$stage_dir/web/site"
cms_dir="$stage_dir/web/cms"
mkdir -p "$caddy_dir" "$site_dir/releases" "$cms_dir/releases"

# Копируем статику в стабильные родительские каталоги и готовим относительные
# symlink `current`, чтобы Caddy не пересоздавался из-за смены путей bind-mount.
swap_assets() {
  local src=$1 base=$2 target="$2/releases/$RELEASE"
  rm -rf "$target"
  cp -a "$src" "$target"
  ln -sfn "releases/$RELEASE" "$base/.current.tmp"
  mv -Tf "$base/.current.tmp" "$base/current"
}

export SITE_ROOT="$site_dir/current"
export CMS_WEB_ROOT="$cms_dir/current"
export SITE_MOUNT="$site_dir"
export SITE_MOUNT_TARGET="/srv/sreda"
export CMS_WEB_MOUNT="$cms_dir"
export CMS_WEB_MOUNT_TARGET="/srv/cms"

caddy_changed=0
python3 "$host_dir/render-cms-caddy.py" "$edge" "$origin" > "$host_dir/Caddyfile.cms"
export CADDYFILE_PATH="$caddy_dir/Caddyfile.cms"
export CADDY_SNIPPET_PATH="$caddy_dir/cms-log-redaction.snippet"
for pair in \
  "$host_dir/Caddyfile.cms:$CADDYFILE_PATH" \
  "$host_dir/cms-log-redaction.snippet:$CADDY_SNIPPET_PATH"; do
  src=${pair%%:*}
  dst=${pair#*:}
  if [[ ! -f "$dst" ]]; then
    install -m 0644 "$src" "$dst"
    caddy_changed=1
  elif ! cmp -s "$src" "$dst"; then
    # Пишем поверх существующего файла, чтобы сохранить inode у single-file bind-mount.
    cat "$src" > "$dst"
    caddy_changed=1
  fi
done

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
"${compose[@]}" up -d --no-build --wait --wait-timeout 90 cms-api
swap_assets "$release_dir/staging-assets/site" "$site_dir"
swap_assets "$release_dir/staging-assets/cms" "$cms_dir"
"${compose[@]}" up -d --no-build caddy
if [[ "$caddy_changed" -eq 1 ]]; then
  "${compose[@]}" exec -T caddy caddy reload --config /etc/caddy/Caddyfile || true
fi

cleanup_old() {
  # Оставляем текущий релиз и последние KEEP_RELEASES-1 предыдущих.
  local keep=$((KEEP_RELEASES - 1))
  if (( keep < 0 )); then keep=0; fi
  local dir
  for dir in "$stage_dir/releases" "$site_dir/releases" "$cms_dir/releases"; do
    [[ -d "$dir" ]] || continue
    find "$dir" -mindepth 1 -maxdepth 1 -type d ! -name "$RELEASE" -printf '%T@ %p\n' \
      | sort -rn | tail -n +"$((keep + 1))" | cut -d' ' -f2- \
      | xargs -r rm -rf || true
  done
  find "$stage_dir" -mindepth 1 -maxdepth 1 -type f -name '*.env' ! -name '.env' ! -name "$RELEASE.env" -printf '%T@ %p\n' \
    | sort -rn | tail -n +"$((keep + 1))" | cut -d' ' -f2- \
    | xargs -r rm -f || true
  docker image ls --format '{{.Repository}}:{{.Tag}}' sreda-cms-api \
    | awk -v current="$CMS_API_IMAGE" '$0 != current && $0 != "sreda-cms-api:<none>"' \
    | tail -n +"$((keep + 1))" \
    | xargs -r docker image rm || true
}

headers=(-H "Host: $SREDA_SITE_HOST" -H 'X-Forwarded-Proto: https')
for _ in {1..30}; do
  if curl -fsS "${headers[@]}" http://127.0.0.1:18080/readyz \
      | python3 -c 'import json, sys; sys.exit(json.load(sys.stdin)["status"] != "ok")'; then
    curl -fsS "${headers[@]}" http://127.0.0.1:18080/cms/login >/dev/null
    curl -fsS "${headers[@]}" http://127.0.0.1:18080/ >/dev/null
    cleanup_old
    printf 'Staging ready at %s\n' "$origin"
    exit 0
  fi
  sleep 2
done
exit 1
