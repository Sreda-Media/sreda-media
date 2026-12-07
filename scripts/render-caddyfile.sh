#!/usr/bin/env bash
# Рендерит deploy/host/Caddyfile.template в готовый Caddyfile.
# Автоматический HTTPS (Lets Encrypt через Caddy) включается, когда
# SREDA_SITE_URL — публичный домен, а DNS и порты 80/443 уже настроены (вне зоны репо).
#
# Использование:
#   SREDA_SITE_URL=sreda.example.ru SREDA_ACME_EMAIL=ops@example.ru \
#     ./scripts/render-caddyfile.sh [output_path]
#
# По умолчанию пишет в /etc/caddy/Caddyfile (требует прав). Для проверки:
#   SREDA_SITE_URL=... SREDA_ACME_EMAIL=... ./scripts/render-caddyfile.sh /tmp/Caddyfile
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$ROOT/deploy/host/Caddyfile.template"
OUTPUT="${1:-/etc/caddy/Caddyfile}"

: "${SREDA_SITE_URL:?SREDA_SITE_URL обязателен (пример: sreda.example.ru)}"
: "${SREDA_ACME_EMAIL:?SREDA_ACME_EMAIL обязателен для ACME-уведомлений Lets Encrypt}"

case "$SREDA_SITE_URL" in
  *"://"*|*" "*) echo "SREDA_SITE_URL должен быть доменом без схемы (пример: sreda.example.ru)" >&2; exit 1 ;;
esac
case "$SREDA_ACME_EMAIL" in
  *@*.*) ;;
  *) echo "SREDA_ACME_EMAIL должен выглядеть как email" >&2; exit 1 ;;
esac

rendered="$(sed \
  -e "s|{{SREDA_SITE_URL}}|${SREDA_SITE_URL}|g" \
  -e "s|{{SREDA_ACME_EMAIL}}|${SREDA_ACME_EMAIL}|g" \
  "$TEMPLATE")"

if grep -q "{{" <<<"$rendered"; then
  echo "Остались не заменённые плейсхолдеры в Caddyfile" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"
printf '%s\n' "$rendered" > "$OUTPUT"
echo "ok: caddyfile — $OUTPUT (site=$SREDA_SITE_URL, acme=$SREDA_ACME_EMAIL)"
