# Runbook — эксплуатация Sreda Media

Документ для дежурного. Актуальная версия: этап 0.1 (статическая витрина).
Основание: ADR 0006 (VPS + Caddy), ADR 0015 (Runtime and Data Operations), issues #7, #9, #14.

## Быстрые ссылки по алертам

Каждое правило Grafana Alerting ссылается на соответствующий якорь ниже. Правила остаются отключёнными до PR #16 и Q-1; включение — отдельное изменение с обновлением проверяющих скриптов.

<a id="sreda-log-errors"></a>
<a id="sreda-health-probe-failed"></a>
<a id="sreda-rollback-finished"></a>
<a id="sreda-grafana-errors"></a>
<a id="sreda-loki-errors"></a>
<a id="sreda-backup-failed"></a>
<a id="sreda-disk-low"></a>
<a id="sreda-slo-fast-burn"></a>
<a id="sreda-slo-slow-burn"></a>
<a id="sreda-backup-stale"></a>

## 1. Состав и адреса

- Публичный адрес витрины — `https://sreda.sielom.ru`.
- На `club-server` публичный Nginx проксирует витрину в Caddy на
  `127.0.0.1:18081`. В этом контуре корень выкладки —
  `/home/ilya/sreda-production`. [Проверка DNS и TLS](DEPLOYMENT.md).
- Caddy (контейнер `sreda-site-production`, `127.0.0.1:18081`) раздаёт симлинк `/home/ilya/sreda-production/current`, который указывает на неизменяемый каталог `/home/ilya/sreda-production/releases/<UTC-метка>`.
- `/home/ilya/sreda-production/releases/.previous` хранит путь к предыдущему рабочему релизу.

Секреты и токены не хранятся в репозитории. Ответственный за доступы — Костя (Zisvit).

## 2. Проверка перед выкладкой

На чистом checkout:

```bash
uvx --from rust-just just build-site
```

Команда проверяет контракт ADR 0014, валидирует материалы и медиа (`just check-content`) и собирает Astro, когда `apps/site` присутствует в main (PR #16). В CI те же шаги выполняются через `site-build` и итоговый статус `ci`.

## 3. Выкладка

Основной путь — CI: merge в main с изменениями `apps/site/**` запускает
`deploy.yml`, который собирает витрину, передаёт артефакт на `club-server`
по SSH в приёмник `~/sreda-production/ci-deploy.sh` (forced command:
ключ CI может только распаковать артефакт и переключить `current`) и
выполняет smoke. Ручная выкладка — для стендов и аварий:

```bash
just build-site
bash ~/sreda-production/deploy-static.sh deploy dist ~/sreda-production/releases ~/sreda-production/current
bash ~/sreda-production/deploy-static.sh verify https://sreda.sielom.ru
```

`~/sreda-production/deploy-static.sh` — серверная копия `scripts/deploy-static.sh` из репозитория. Скрипт отказывается выкладывать артефакт без `index.html` и `404.html`, копирует его в новый каталог с UTC-меткой и только после проверки состава переключает symlink атомарно. Caddy продолжает раздавать прежний каталог, пока переключение не завершено.

## 4. Откат

```bash
bash ~/sreda-production/deploy-static.sh rollback ~/sreda-production/releases ~/sreda-production/current
bash ~/sreda-production/deploy-static.sh verify https://sreda.sielom.ru ~/sreda-production/releases/<предыдущий>
```

Откат — это переключение symlink на предыдущий релиз, этот каталог не пересобирается. Если previous-указателя нет, скрипт останавливается с ошибкой: в таком случае используется список `~/sreda-production/releases` и ручное переключение с фиксацией действия в журнале инцидента.

## 5. Признаки инцидента

- Uptime Kuma сообщает о недоступности (или, наоборот, о восстановлении) публичной витрины.
- `verify` возвращает код отличный от 200 для главной или отличный от 404 для несуществующей страницы.
- Пользователи сообщают об устаревшем содержимом после выкладки.

## 6. Реагирование

1. Зафиксировать время, адрес и симптом; открыть карточку инцидента.
2. Проверить, что `current` указывает на ожидаемый релиз: `readlink ~/sreda-production/current`.
3. Проверить главную и 404 через `scripts/deploy-static.sh verify ...`.
4. При подозрении на плохой артефакт выполнить откат по §4.
5. При недоступности VPS целиком — использовать независимую точку проверки (внешний мониторинг); она ещё не настроена, это открытая зависимость этапа 0.1 (#14).
6. После восстановления записать причину, действие и время восстановления в карточку.

## 7. Мониторинг и наблюдаемость

Наблюдаемость Sreda — самостоятельный стек:
Uptime Kuma проверяет доступность витрины (`https://sreda.sielom.ru`,
staging `https://staging.sreda.sielom.ru`), Grafana + Alloy + Loki собирают
логи, Prometheus с профилем `logs` выполняет внешнюю пробу
`sreda-external`, GlitchTip отвечает за исключения (#14).
Автоматическая доставка конфигураций описана в
[monitoring.md](monitoring.md#автоматическая-cd-наблюдаемости).

Базовый контур логирования **включён по умолчанию**: Loki + Alloy + Grafana
поднимаются из `deploy/observability/docker-compose.yml` (Compose-проект
`sreda-observability`) без дополнительных профилей. Alloy собирает Caddy и
Docker stdout без сэмплирования; локальная разработка и CI этого compose не
требуют. Prometheus, node_exporter, PostgreSQL и GlitchTip остаются под
profiles. Схема SQL — `deploy/observability/schema.sql`, дашборд —
`deploy/observability/grafana-dashboards/overview.json`, контракт логов
проверяется через отдельный path-aware job `log-schema` в `ci.yml`
(локально — `just check-logs` в составе `just verify`). Решение по Kafka и
триггеры его возврата описаны в ADR 0005. `serv` не используется.

Серверные секреты хранятся только в `.env` на VPS (права `0600`, владелец
`root`): для наблюдаемости — `/srv/sreda/observability-cd/shared/observability/.env`
с `SREDA_SITE_URL`, паролями Grafana/PostgreSQL, Telegram и proxy; для Kuma
при необходимости — `/srv/sreda/observability-cd/shared/uptime-kuma/.env` с
теми же proxy-переменными. Пути явно передаются в `docker compose` через
`--env-file`.

Grafana provisioning лежит строго в подпапках
`deploy/observability/grafana-provisioning/{datasources,dashboards,alerting}/`.
Telegram contact point `sreda-telegram` и политики уже входят в основной
`deploy/observability/docker-compose.yml`; достаточно заполнить серверный
`.env` и пересоздать Grafana:

```bash
cd /srv/sreda/observability-cd/current/deploy/observability
docker compose --env-file /srv/sreda/observability-cd/shared/observability/.env --profile logs config -q
docker compose --env-file /srv/sreda/observability-cd/shared/observability/.env --profile logs up -d --no-deps --force-recreate grafana
```

При CD конфигурация Prometheus с внешней пробой генерируется приёмником в
`/srv/sreda/observability-cd/shared/overrides/prometheus.yml` из
`prometheus.yml` релиза и `prometheus-external.yml.template`, а
`shared/overrides/observability.yml` монтирует её в контейнер. Приёмник
также обновляет копии `alloy-config*.alloy` и symlink-каталог
`shared/overrides/container-logs` и пересоздаёт Alloy/Prometheus после
применения. Не заменяйте эти файлы вручную без повторного запуска
deployment. На общем хосте
отмените публикацию портов 9090 и 9100 через `!reset []` в override; в
`extra_hosts` blackbox-exporter сопоставьте имя из URL с `host-gateway`,
чтобы проверялись TLS и Caddy с хоста.

Проверьте конфигурацию и мониторинг через `docker compose exec` в проекте
наблюдаемости:

```bash
cd /srv/sreda/observability-cd/current/deploy/observability
docker compose --env-file /srv/sreda/observability-cd/shared/observability/.env --profile logs exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
docker compose --env-file /srv/sreda/observability-cd/shared/observability/.env --profile logs exec -T prometheus promtool query instant http://127.0.0.1:9090 up
docker compose --env-file /srv/sreda/observability-cd/shared/observability/.env --profile logs ps
```

Для `sreda-external` ожидаются `up=1`, `probe_success=1` и
`probe_http_status_code=200` для `https://sreda.sielom.ru/`; проверьте
панели обоих SLO-дашбордов через datasource Grafana. Grafana health
доступна по `http://127.0.0.1:3000/api/health`, Kuma — по
`http://127.0.0.1:3001/`.

Проверьте бота и чат одним тестом contact point, затем временным правилом с
уникальным названием, `vector(1)` и `enabled="true"` (Firing → `vector(0)` →
Resolved, без дублей за 5 минут); при неопределённом исходе отправки сначала
сверьте чат. Автоматический deployment тестовые Telegram-сообщения не
отправляет. Постоянные уведомления двух burn-rate правил уже включены;
остальные события попадают в круглосуточно заглушённую ветку.

Репетиция канала — `uvx --from rust-just just alert-drill`: статический
контроль плюс тестовая запись в Loki (если локальный Loki не поднят,
инъекция пропускается). Здоровье контура проверяется `just obs-health` —
только чтение `docker compose ps` и HTTP-эндпоинтов; `DRY_RUN=1` печатает
план без обращений.

Мониторы Uptime Kuma (`sreda-main` → HTTP 200, `sreda-404` → HTTP 404,
интервал 60 с, уведомление `telegram-sreda`) синхронизируются из
`deploy/uptime-kuma/monitors.json` через `provision-uptime-kuma.sh` /
`sync-uptime-kuma.py`. Ручной план без записи и ручной rollback наблюдаемости
описаны в [monitoring.md](monitoring.md#ручной-dry-run-и-принудительная-выкладка)
и [monitoring.md](monitoring.md#диагностика-отказа-и-ручной-rollback).
Перед включением CD выполните `just check-observability-deploy` и
`just check-kuma-api`.

При настройке мониторинга обязательны: дедупликация уведомлений, защита от
alert storm, проверка восстановления после недоступности, документирование
ограничения при падении VPS и фактические расходы
(память/CPU/диск/стоимость).


### Loki на club-server

Loki работает в собственном Compose-проекте наблюдаемости Sreda
(`sreda-observability`). Alloy и Grafana обращаются к `http://loki:3100`,
история хранится в volume `loki-data` этого проекта. Фактические имена
проекта и volume сверяются при подключении CD по
[инструкции наблюдаемости](monitoring.md#первичная-настройка-vps).

Проверяйте `curl --fail http://127.0.0.1:3100/ready` на VPS. После изменения
повторяйте проверку раз в минуту пять минут. При ответе `503` сохраните
UTC-время и тело ответа. В проекте наблюдаемости проверьте состояние и
логи через `docker compose exec`/`logs`:

```bash
cd /srv/sreda/observability-cd/current/deploy/observability
docker compose --env-file /srv/sreda/observability-cd/shared/observability/.env --profile logs ps loki
docker compose --env-file /srv/sreda/observability-cd/shared/observability/.env --profile logs logs --since 10m loki
```

Для проверки доставки выполните GET на
`https://staging.sreda.sielom.ru/api/v1/users/` без учётных данных.
Сохраните время, HTTP-статус и заголовок `X-Request-Id`. Найдите
`request_finished` с этим ID в stdout CMS и затем в Loki за окно проверки.

```logql
{compose_project="sreda-cms-staging",service="cms-api"}
  | json
  | event="request_finished"
  | request_id="<X-Request-Id>"
```

До переименования, 7 декабря 2026 года, маршрут из Grafana вернул `ready`.
В 12:07:29 по Екатеринбургу CMS вернула `401`, событие с тем же ID и статусом
найдено в stdout и Loki. Исторический `503` не блокирует приёмку.
Вернитесь к его диагностике, если ошибка повторится.

<a id="cms-glitchtip"></a>
### Приёмка GlitchTip для CMS

Для приёмки нужен хост с Linux-контейнерами, Docker Compose, Python/uv и отдельной тестовой БД CMS с правом создания баз pytest. Команды выполняются из корня репозитория в Bash. Для теста скопируйте `apps/cms-api/.env.example` в локальный `apps/cms-api/.env` и задайте параметры тестовой PostgreSQL. У CMS и GlitchTip разные базы и учётные записи.

На стенде CMS GlitchTip входит в `deploy/host/docker-compose.prod.yaml` под профилем `errors`; ниже описана изолированная приёмка на отдельном compose.

Подготовьте временные настройки и запустите GlitchTip вместе с локальным Alloy/Loki. GlitchTip доступен только через loopback. [ADR 0020](adr/0020-cms-error-reporting.md)

```bash
export GLITCHTIP_PORT=18000
export GLITCHTIP_DOMAIN=http://127.0.0.1:18000
export GLITCHTIP_SECRET_KEY="$(openssl rand -hex 32)"
export GLITCHTIP_DB_PASSWORD="$(openssl rand -hex 24)"
export GRAFANA_ADMIN_PASSWORD="$(openssl rand -hex 24)"
export SREDA_DEV_LOG_DIR="$(mktemp -d)"
chmod 755 "$SREDA_DEV_LOG_DIR"
export CMS_GLITCHTIP_SMOKE_LOG="$SREDA_DEV_LOG_DIR/cms.jsonl"
touch "$CMS_GLITCHTIP_SMOKE_LOG"
chmod 644 "$CMS_GLITCHTIP_SMOKE_LOG"

docker compose -p cms-tracker-smoke -f deploy/observability/docker-compose.yml --profile errors up -d glitchtip
docker compose -p cms-tracker-logs -f deploy/dev/docker-compose.yml up -d alloy
```

Когда UI ответит, зарегистрируйте первого пользователя, создайте организацию и проект `cms-api-smoke`, скопируйте его DSN. Сохраните DSN в окружении только для конкретной проверки.

```bash
read -rs CMS_GLITCHTIP_SMOKE_DSN
export CMS_GLITCHTIP_SMOKE_DSN
export RELEASE="cms-smoke-$(date -u +%Y%m%dT%H%M%SZ)"
(cd apps/cms-api && uv run pytest -q -s tests/test_error_reporting.py::test_glitchtip_smoke)
```

- В GlitchTip откройте одну проблему с двумя событиями `RuntimeError` из этого релиза. Для каждого события сверьте тег `request_id` с двумя ID из вывода теста. Убедитесь, что в JSON события есть координаты кадров и отсутствует строка `private-tracker-canary`.
- В Loki на `127.0.0.1:13100` найдите по одной записи на ID запросом LogQL `{job="dev-examples"} | json | event="request_finished" | request_id="<id>"`. Проверьте `status_code=500` и отсутствие контрольной строки, в том числе в локальном JSONL.
- Для ресурсных замеров запишите `docker stats --no-stream` для GlitchTip, его PostgreSQL, Alloy и Loki в простое и во время серии повторных запусков smoke. Снимите размер БД GlitchTip до и после серии командой `docker compose -p cms-tracker-smoke -f deploy/observability/docker-compose.yml exec -T glitchtip-db psql -U glitchtip -d glitchtip -c "select pg_database_size(current_database());"`. К отчёту приложите образ с digest, окно наблюдения, CPU, пиковую RAM, рост диска и наличие рестартов или OOM. [Ресурсный gate](adr/0005-observability-glitchtip.md)
- Остановите GlitchTip командой `docker compose -p cms-tracker-smoke -f deploy/observability/docker-compose.yml stop glitchtip` и повторите тот же тест. Ожидаются новые записи в Loki, два обезличенных HTTP 500 и HTTP 200 от обеих проб. Время доставки при штатном завершении теста ограничено таймаутом SDK.
- Завершите изолированную проверку командами `docker compose -p cms-tracker-smoke -f deploy/observability/docker-compose.yml down` и `docker compose -p cms-tracker-logs -f deploy/dev/docker-compose.yml down`. Перед включением DSN на целевом хосте выполните ресурсный gate на его фактическом стеке. Для отката очистите `SENTRY_DSN` и перезапустите CMS.


## 8. Резервное копирование и восстановление (этап 0.2)

Бэкап операционных событий PostgreSQL и пользовательских данных Grafana:

```bash
BACKUP_DIR=/srv/sreda/backups just backup-obs
```

Скрипт `scripts/backup-observability.sh` снимает `pg_dump` (профиль `sql` должен быть поднят) и tar volume Grafana, проверяет сжатие и пишет манифест SHA256 с UTC-меткой. Устаревшие копии удаляются по `RETENTION_DAYS` (по умолчанию 14 дней). Loki не копируется: логи имеют собственный retention 30 дней, восстановление логов не предусмотрено. Рецепты `backup-obs`/`restore-obs` намеренно не входят в `just verify`.

Если задан `SREDA_BACKUP_AGE_RECIPIENT`, скрипт дополнительно шифрует оба архива через `age` и удаляет открытые копии; в манифест попадают уже `.age`-файлы. При восстановлении задайте `SREDA_BACKUP_AGE_IDENTITY` — `restore-observability.sh` расшифрует архивы во временном каталоге и удалит его после работы. Без получателя шифрование не включается, поведение остаётся прежним.

Бэкап пишет структурированные события `backup_started`, `backup_finished`, `backup_failed` в `SREDA_BACKUP_LOG` (по умолчанию `/var/log/sreda/backup.jsonl`). Alloy подхватывает этот файл через `loki.source.file "backup"`, поэтому ошибки бэкапа видны в Loki и по ним подготовлено правило `sreda-backup-failed` (пока отключено).

Безопасная репетиция без PostgreSQL и внешних путей:

```bash
uvx --from rust-just just backup-drill
```

Команда работает в `mktemp -d` и только в `DRY_RUN=1`: проверяет оба скрипта и механизм SHA256-манифеста, ничего не удаляя и не перезаписывая.

Регулярный запуск на VPS — пример unit-файлов в `deploy/observability/backup.service` и `backup.timer`:

```bash
sudo install -m 0644 deploy/observability/backup.service /etc/systemd/system/
sudo install -m 0644 deploy/observability/backup.timer /etc/systemd/system/
sudo install -d -m 0700 /etc/sreda
# Заполнить /etc/sreda/observability-backup.env: BACKUP_DIR, POSTGRES_OBSERVABILITY_PASSWORD, OBS_COMPOSE_FILE
sudo systemctl daemon-reload
sudo systemctl enable --now backup.timer
```

Альтернатива через cron: `0 3 * * * BACKUP_DIR=/srv/sreda/backups /srv/sreda/scripts/backup-observability.sh`.

Для локальной проверки контура без конфликта портов используйте [DEV-OBSERVABILITY.md](DEV-OBSERVABILITY.md).

Восстановление по UTC-метке из имени файла:

```bash
CONFIRM=1 just restore-obs <UTC-метка>
```

Скрипт `scripts/restore-observability.sh` сверяет манифест, перезаписывает таблицы SQL, останавливает Grafana, распаковывает volume и поднимает сервис обратно. Только SQL можно восстановить командой `CONFIRM=1 ./scripts/restore-observability.sh <UTC-метка> --sql-only`. Без `CONFIRM=1` скрипт отказывается; репетицию делать на тестовом окружении до боевого применения.

## 9. Локальные инструменты DevOps

Версии инструментов зафиксированы в `mise.toml`, но файл необязателен: `just bootstrap` подхватит их, только если `mise` уже установлен, иначе напечатает инструкцию и просто поставит зависимости через pnpm/uv. Документацию можно смотреть локально командой `just docs-serve` — публикация в GitHub Pages по-прежнему требует `ENABLE_DOCS_PAGES=true`.

Подпись статического артефакта подготавливается отдельно: `just sign-artifact dist` (cosign keyless, `.sig`/`.pem` и `artifact.sha256`). В CI шаг из `site-build.yml` вызывается неблокирующе (`continue-on-error: true`) и не входит в обязательный `verify`: нужен реальный адрес выкладки и OIDC. Если `cosign` не установлен, скрипт честно сообщает о пропуске.

Резервная репетиция `just backup-drill` запускается ночью workflow `backup-drill.yml` (только `DRY_RUN`, вне обязательного статуса). Документация проверяется ежедневно заданием `docs-check` в `docs-pages.yml` через `mkdocs build --strict` без публикации; та же strict-сборка входит в `just verify` через `just docs-build` и работает во временном каталоге.

Выкладка описана кодом в `.github/workflows/deploy.yml`: при push в main с изменениями `apps/site/**` (а также вручную через `workflow_dispatch`) собирается витрина, Environment `sreda-production`, подготовка хэша/подписи (`sign-artifact.sh`), сверка (`verify-artifact.sh`), передача артефакта на сервер по SSH ключом `SREDA_DEPLOY_KEY` в приёмник `ci-deploy.sh` (forced command: ключ может только распаковать артефакт и переключить `current`), затем smoke на `https://sreda.sielom.ru`. Хост закреплён в `SREDA_DEPLOY_KNOWN_HOSTS`. Workflow ничего не публикует без `ENABLE_DEPLOY=true`; ручной запуск по умолчанию dry-run, выкладка — только при явном `dry_run=false`. Smoke отдельно запускается командой `just smoke <url>`: главная ожидает 200, несуществующая страница 404, при заданном `SREDA_SMOKE_MARKER` проверяется маркер контента.

Автоматическая выкладка наблюдаемости и Uptime Kuma — `.github/workflows/observability-deploy.yml`. Push в `main` с изменениями конфигураций проходит валидацию и архивирование, затем после `ENABLE_OBSERVABILITY_DEPLOY=true` передаёт архив по SSH в ограниченный приёмник на VPS с environment `observability-production`; ручной запуск по умолчанию выполняет dry-run без SSH. При ошибке приёмник возвращает предыдущий релиз и завершает deployment ненулевым кодом. Откат вручную, диагностика, расположение серверных `.env`/overrides и отключение автовыкладки описаны в [monitoring.md](monitoring.md#диагностика-отказа-и-ручной-rollback).

Репетиция provisioning алертов по расписанию — `alert-drill.yml` (по понедельникам, `continue-on-error`, проверяет provisioning без изменения маршрутов). Конфигурация Docker Compose и корневого `Dockerfile` проверяется неблокирующими шагами в `supply-chain.yml` (`docker compose config` и hadolint). Dependency review и OSV-сканирование работают в отдельном неблокирующем `dependency-review.yml` и не влияют на обязательный статус `ci`.

Для полного гейда CMS API локально нужен PostgreSQL 18: `just api-db-up` поднимает контейнер на `127.0.0.1:55432`, `just verify` использует этот порт автоматически, `just api-db-down` останавливает его. Подробности — [DEV-API.md](DEV-API.md). В CI рецепт пропускается: там свой сервис на 5432.

## 10. Открытые зависимости

- PR #16 — собираемый Astro-сайт в main.
- #14 — мониторинг, уведомления, Grafana/Alloy/Loki, GlitchTip, backup/restore.
- #41 — конфигурация Django для `deploy-strict` (относится к CMS, не к витрине).

## Учебные репетиции

`just chaos-twin <scenario>` и `just chaos-drill` — учебные smoke-имитации в отдельном Compose-проекте `sreda-chaos`: без портов, без `/srv`, без systemd и без включения алертов. Они не доказывают детектирование, доставку уведомлений или восстановление.

`just sre-digest` — демо по фиксированному локальному файлу `docs/examples/logs/sreda-sample.jsonl`. Это не контракт входа и не анализ реальных логов: критерий релевантности и источник событий нужно определить отдельно.
