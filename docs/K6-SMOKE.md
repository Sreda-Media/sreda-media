# Нагрузочный smoke на k6 (issue #71)

Два коротких сценария для разового прогона перед приёмкой 0.2/0.3. `k6` не
работает фоном и не расходует RAM между прогонами.

## Сценарии

- `deploy/k6/site.js` — корень витрины и ожидаемый 404;
- `deploy/k6/cms-api.js` — `/healthz` и `/readyz` CMS API.

## Запуск

```bash
DRY_RUN=1 just k6-site          # только план
just k6-site                    # витрина
just k6-api                     # CMS API
SREDA_SITE_URL=https://... just k6-site
```

Переменные: `SREDA_SITE_URL`, `SREDA_API_URL`, `K6_VUS`, `K6_DURATION`,
`K6_P95_MS`, `K6_ERROR_RATE`. Пороги по умолчанию: p95 < 500 мс, процент ошибок
< 1%. Точные значения для приёмки согласовываются с `@Cewerty`.

Если `k6` не установлен, `scripts/run-k6.sh` честно возвращает `SKIP` (exit 3).

## Формат отчёта

В PR прикладывается stdout `k6`: `http_req_duration p(95)`, `http_req_failed`,
`iterations`, `checks`. `does_not_prove`: продакшен-доступность, реальный RPS под
боевой нагрузкой и корректность бизнес-логики CMS.
