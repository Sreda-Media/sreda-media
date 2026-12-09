# Локальный dev-стенд CMS

Единый стенд для команды поднимается одной командой:

```bash
cp deploy/dev/.env.example deploy/dev/.env
just dev-stack-up
```

В стек входят `cms-api`, `cms-web`, PostgreSQL и Dozzle. Прикладной код не
изменяется: образы собираются из корня репозитория файлами
`deploy/dev/Dockerfile.cms-api` и `deploy/dev/cms-compose.yml`.

## Доступ

| Компонент | Адрес |
| --- | --- |
| cms-web | <http://127.0.0.1:5173> |
| cms-api | <http://127.0.0.1:8000> |
| PostgreSQL | `127.0.0.1:55432` |
| Dozzle (live-логи) | <http://127.0.0.1:9999> |

Остановка: `just dev-stack-down`. Логи стеков: `just dev-stack-logs`.

## Окружение

Все секреты и параметры берутся только из `deploy/dev/.env`, который не
коммитится. Шаблон — `deploy/dev/.env.example`. В нём синтетические значения
только для локальной разработки; в продакшен они не используются.

## Границы

- Локальный Loki/Grafana в этот стек **не входит** — для live-логов используется
  Dozzle. Стек локальной наблюдаемости из `deploy/dev/docker-compose.yml`
  поднимается отдельно рецептами `just obs-up` / `just obs-down`.
- Healthcheck `cms-api` использует фактический контракт Ильи: `/healthz` и
  `/readyz`. Структурные логи проверяются по `correlation_id` UUIDv4 через
  `just check-cms-health-contract`; эта проверка read-only и не доказывает
  реальную доступность или попадание логов в Loki.
- Реальный деплой, `ENABLE_*` и алерты не включаются.
