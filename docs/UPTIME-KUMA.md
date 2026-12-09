# Uptime Kuma: зона ответственности (issue #69)

`deploy/uptime-kuma/` содержит шаблон мониторинга и локальный compose. Реальные
адреса появляются после Q-1 и живого health endpoint CMS.

## Разделение зон

- **Uptime Kuma** — быстрые HTTP-проверки витрины и `/healthz` CMS, уведомления
  в Telegram и статус-страница.
- **Prometheus / Blackbox Exporter** — метрики доступности и SLO, долгосрочные
  тренды. Kuma не дублирует метрики.

## Конфигурация

`deploy/uptime-kuma/monitors.json` использует только плейсхолдер `${SREDA_SITE_URL}`.
Секреты (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `KUMA_ADMIN_PASSWORD`) задаются
через `.env`, который не коммитится; шаблон — `deploy/uptime-kuma/.env.example`.

Проверка конфигурации (read-only, входит в `verify`):

```bash
just check-uptime
```

Локальный запуск:

```bash
docker compose -f deploy/uptime-kuma/docker-compose.yml up -d
```

Проверка сообщает готовность шаблона; она не доказывает живую доставку Telegram,
доступность сайта после Q-1 или включённые `ENABLE_*`.
