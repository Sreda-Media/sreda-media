# Uptime Kuma: зона ответственности (issue #69)

`deploy/uptime-kuma/` пока содержит **шаблон**, не активные мониторы. Реальные
адреса появляются после Q-1 и живого health endpoint CMS.

## Разделение зон

- **Uptime Kuma** — быстрые HTTP-проверки витрины и `/healthz` CMS, уведомления
  в Telegram и статус-страница.
- **Prometheus / Blackbox Exporter** — метрики доступности и SLO, долгосрочные
  тренды. Kuma не дублирует метрики.

## Конфигурация

`monitors.json` использует только плейсхолдер `${SREDA_SITE_URL}`. Секреты
(`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `KUMA_ADMIN_PASSWORD`) задаются через
`.env`, который не коммитится; шаблон — `deploy/uptime-kuma/.env.example`.

Проверка конфигурации:

```bash
just check-uptime-kuma
```

Она read-only и сообщает `SKIP`, пока нет реального адреса и мониторы не
активированы. Никакие алерты и `ENABLE_*` этой проверкой не включаются.
