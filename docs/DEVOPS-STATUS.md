# DevOps — текущий статус

> **Ветка:** `feat/cms-telegram-auth-redis-staging`  
> **Обновлено:** 08.12.2026  
> **Ответственный:** Костян (Zisvit), DevOps; актуализация по фактическому контуру — Илья  
> **Принцип:** готовим заранее, включаем только когда объект и адрес существуют.

Эта страница — короткий срез последних DevOps-задач: что уже лежит в ветке, что
проверено, что намеренно выключено и где искать детали. Полные процедуры остаются
в [Runbook](runbook.md), [Мониторинге](monitoring.md) и
[DEPLOYMENT](DEPLOYMENT.md).

## Последние коммиты

| Коммит | Тема | Суть |
| --- | --- | --- |
| `3b88595` | `fix(ci): install pnpm and Node before building the site in deploy workflow` | `pnpm/action-setup`, Node 22, `pnpm install` перед `just build-site`; иначе CI падал. |
| `5457e94` | `feat(backup): emit freshness metric and heartbeat from local mode` | `cms_backup.prom` в local-режиме, textfile collector, GitHub dead-man check. |
| `04e9412` | `feat(observability): add filtered Alloy and docker-socket-proxy` | Только `sreda-*` контейнеры, чужие логи не текут. |
| `ddcc32f` | `fix(observability): make Telegram contact point provision on shared host` | Block scalar для `chatid`, proxy для Telegram API. |
| `1602978` | `feat(deploy): auto-deploy site to production on merge` | Push в `main` → SSG → SSH forced-command → atomic release → smoke. |
| `b3651cc` | `chore(devops): add deploy gates and non-blocking CI drills` | Deploy workflow как код, smoke-проверка, периодические алерты, Docker lint, dependency review и OSV, MkDocs в `verify`. |
| `3c631b7` | `chore(devops): add local guards, caches and coverage drills` | Кеши инструментов, coverage, link checker, валидация Uptime Kuma, `pre-commit`, `verify-artifact`, ротация секретов. |
| `6a1f51c` | `chore(devops): add uptime kuma config and ci drills` | `monitors.json`, provision-скрипт, restore-drill, Lighthouse-заготовка, Trivy v0.35.0. |
| `386faa4` | `ci(devops): automate local API DB and scheduled drills` | Локальный PostgreSQL 18 на `55432`, ночной backup-drill, cosign, ежедневный `docs-check`. |

### Что сделано в `3c631b7`

- Кеш `actionlint`/`gitleaks` через `actions/cache@v4.2.0` — быстрее повторные прогоны.
- Неблокирующий coverage: `scripts/collect_coverage.sh` + workflow `coverage.yml`.
- Ежедневная проверка ссылок: `scripts/check_links.py` + `docs-links.yml`.
- Валидация конфигурации Uptime Kuma как кода: `scripts/check_uptime_config.py`, рецепт `check-uptime` внутри `verify`.
- Локальный `scripts/pre-commit.sh` и сверка артефакта `scripts/verify-artifact.sh`.
- Памятка [Ротация секретов](SECRET-ROTATION.md).

### Что сделано в `b3651cc`

- `.github/workflows/deploy.yml`: ручной выкладки с `dry_run=true` по умолчанию и guard `ENABLE_DEPLOY=true`.
- `scripts/smoke-static.sh`: главная `200`, несуществующая страница `404`, маркер контента.
- `scripts/sign-artifact.sh`: хэш создаётся всегда, cosign-подпись опциональна.
- `.github/workflows/alert-drill.yml`: еженедельная репетиция правил, алерты остаются выключенными.
- Docker lint в `supply-chain.yml`: `docker compose config` и hadolint v3.5.0.
- `.github/workflows/dependency-review.yml`: Dependency Review и OSV, оба неблокирующие.
- `docs-build` добавлен в `just verify`: MkDocs `--strict` во временном каталоге, без публикации.

## Карта проверок

| Проверка | Где запускается | Блокирует `ci`? | Комментарий |
| --- | --- | --- | --- |
| `ci` | `ci.yml`, PR и `push main` | Да | Единственный обязательный статус в ruleset. |
| `log-schema`, `workflows-lint`, `conventions`, `config-lint`, `secrets`, `ops-checks`, `tests`, `site-build`, `cms-api` | внутри `ci.yml` | Да | Базовые проверки и `ops-checks` идут всегда; компонентные — path-aware, пропуск допустим только если проверка не применима. |
| `check-image-pins`, `check-host-config`, `check-runbook`, `check-uptime`, `check-ops-policy`, `check-alerts`, `check-alert-runbooks`, `check-slo`, `logs-profile-check`, `check-env-contract`, `check-ports` | `ops-checks.yml` (через `just`), внутри `ci` | Да | Те же рецепты доступны локально в `just verify`; зелёный `ci` покрывает `deploy/`, `scripts/` и команды runbook. |
| `audit-workflows`, `audit-hardening` | `workflows-lint.yml` (через `just`), внутри `ci` | Да | SHA-пины и права workflow проверяются вместе с actionlint/zizmor. |
| `docs-build` | `conventions.yml` (через `just`), внутри `ci` | Да | MkDocs strict собирается на каждом PR, а не только в ежедневном `docs-pages`. |
| `just verify` | Локально | — | Полный локальный gate; каждый его рецепт входит в один из job'ов `ci` (часть — path-aware). |
| `supply-chain`, `dependency-review`, `coverage`, `docs-links`, `backup-drill`, `alert-drill`, `lighthouse`, `restore-drill` | Отдельные workflow | Нет | `continue-on-error` или вне `needs` агрегатора. |
| `deploy.yml` | `push main` (`apps/site/**`) + `workflow_dispatch` | Нет | Guard `ENABLE_DEPLOY`; push выкладывает сразу, ручной запуск по умолчанию `dry_run=true`. |
| `docs-pages.yml` | `workflow_dispatch` + ежедневный `docs-check` | Нет | Публикация только при `ENABLE_DOCS_PAGES=true`. |

## Новые проверки готового контура

| Проверка | Запуск | Суть |
| --- | --- | --- |
| `check-host-config` | `just verify` / CI | Хостовые шаблоны Caddy/Docker/journald как код, без секретов и реального домена. |
| `check-slo` | `just verify` / CI | Сверка `docs/slo.md`, `slo.json`, дашборда и выключенных правил алертов. |
| `check-runbook` | `just verify` / CI | Команды `just` и `scripts/*` в bash-блоках `docs/*.md` сверены с репозиторием. |
| `audit-workflows` | `just verify` / CI | SHA-пины внешних GitHub Actions в workflow. |
| `audit-hardening` | `just verify` / CI | Права workflow, persist-credentials, отсутствие github.event.* в run:. |
| `check-alert-runbooks` | `just verify` / CI | Каждое правило алерта ссылается на существующий якорь в runbook. |
| `doctor` | Отдельно | Справка по инструментам, всегда exit 0; ничего не включает. |
| `dr-drill` | Отдельно | DR-репетиция во временном каталоге, без `/srv` и systemd. |
| `check-github-policy` | Отдельно, read-only | Только чтение защиты `main`; GitHub не меняется. |
| `release-manifest` | Вручную, вне `verify` и CI | Манифест артефакта как код, без подписи и выкладки. |
| `check-env-contract` | `just verify` / CI | Имена `${VAR}` сверены с шаблонами окружения, значения не печатаются. |
| `check-ports` | `just verify` / CI | Карта портов dev/prod, только `127.0.0.1`, без коллизий. |
| `check-image-pins` | `just verify` / CI | Образы зафиксированы по тегу или digest; `latest` запрещён. |
| `check-ops-policy` | `just verify` / CI | Backup 24ч, ресурсный gate ADR 0006 §4, дефолты логирования. |
| `release-readiness` | Вручную, вне `verify` и CI | Таблица готовности с вердиктом `READY`/`NO-GO`; ничего не включает. |
| `check-commits` | Вручную, вне `verify` и CI | Subject, тело и `Refs:` новых коммитов. |
| `check-issues` | Вручную, вне `verify` и CI | Read-only отчёт о карточках без label/assignee и stale. |

Правила алертов остаются выключенными до ресурсного gate; Telegram-доставка уже
проверена. Выкладка активируется после PR/merge CD-ветки. Хостовые шаблоны,
SLO/DR, DX-утилиты и read-only политика реализованы; SBOM загружается как
артефакт в `supply-chain.yml`.

## Локальные команды

```bash
# Полная проверка чистого checkout (PostgreSQL поднимается отдельно)
just api-db-up
just verify
just api-db-down

# Точечные проверки
just check-logs          # контракт структурированных логов
just check-alerts        # Grafana provisioning, правила должны быть выключены
just check-uptime        # Uptime Kuma monitors.json
just link-check          # относительные ссылки в docs/
just docs-build          # mkdocs build --strict без публикации
just alert-drill         # статический контроль + тест в Loki, если он поднят
just backup-drill        # безопасная репетиция в DRY_RUN=1
just obs-health          # только чтение уже поднятого контура
just logs-profile-check  # profiles/logs и датасорс Grafana без запуска сервисов

# Артефакт static site
just build-site
just sign-artifact dist
just verify-artifact dist
just smoke https://sreda.sielom.ru
```

## Статус на 08.12.2026

| Задача | Что сделано | Что осталось |
| --- | --- | --- |
| CD витрины | Production-витрина работает (`https://sreda.sielom.ru`, HTTPS + smoke). SSH-приёмник `ci-deploy.sh` с forced-command установлен и проверен. `deploy.yml` дополнен узлом/`pnpm` и запушен в ветку; `ENABLE_DEPLOY=true`, ключ и known_hosts в environment `sreda-production`. | Провести через PR в `main`; затем dry run, штатная выкладка и rollback с публичным smoke. |
| CD CMS staging | `cms-staging.yml` и релиз с Valkey лежат в ветке; Environment `cms-staging`, переменные и SSH-секреты заведены. Стенд работает на предыдущем релизе. | Провести через PR в `main`; вручную прогнать workflow, проверить вход на Valkey и совместимость отката. |
| Ресурсный gate | Активный замер ~43 мин: idle → 2/5/10/15 RPS → log-burst 10/30/60 строк/с → дашборды → cooldown. Guard только по памяти (`MemAvailable`/`SwapFree`); абсолютный `load1` на shared-host не используется. Первый прогон остановлен ложным guard по `load1` (всплеск давал `cadvisor` 2000%+, наши контейнеры — 8%). | Собрать `gate-report.md` по завершении v2, зафиксировать маржинальную RAM/CPU, отсутствие OOM, решение по `logs` и отдельное по `sql`. |
| `sreda-external` и правила | Проба активна на `https://sreda.sielom.ru/` через `host-gateway`: `up=1`, `probe_success=1`, HTTP 200. Оба SLO-дашборда получают данные из `prometheus` (проверено `/api/ds/query`). Выражения закреплены на prod `instance`. | После gate включить `sreda-slo-fast-burn` и `sreda-slo-slow-burn`; `sreda-backup-stale` ждёт метрику. |
| Доставка алертов | Серверный contact point `sreda-telegram` провизионится. Telegram API с хоста недоступен напрямую — добавлен `HTTPS_PROXY`/`HTTP_PROXY` и `NO_PROXY` для внутренних датасорсов. Один Test вернул HTTP 200, сообщение пришло в чат. | Ничего; критерий — одно тестовое сообщение. |
| Offsite-бэкап CMS | Yandex Object Storage исключён из-за бюджета. Локальный cron + age + SHA-256 работает; `local`-режим пишет `cms_backup.prom` (`cms_backup_last_success_timestamp_seconds`), метрика уже скрейпится Prometheus. Добавлен ежедневный GitHub-чек доступности сайта (потеря хоста) и поддержка `CMS_BACKUP_PING_URL`. | Опционально задать `CMS_BACKUP_PING_URL` (HealthAPI/healthchecks.io/Uptime Kuma) для push-heartbeat. |

## Подготовлено, но не включено

| Что | Почему выключено | Как включить |
| --- | --- | --- |
| Мерж CD-ветки в `main` | Изменения запушены в `feat/cms-telegram-auth-redis-staging`; `main` пока со старым `deploy.yml` | PR → merge; после merge push в `apps/site/**` выкладывает сам |
| Uptime Kuma мониторы | Требуется настройка мониторов для production URL | Применить `scripts/provision-uptime-kuma.sh` |
| Два правила сгорания бюджета | Ждут ресурсного gate; Telegram env уже задан, доставка проверена | После `gate-report.md`: `labels.enabled="true"` у `sreda-slo-fast-burn` и `sreda-slo-slow-burn` |
| `sreda-backup-stale` | Ждёт первую метрику свежести (textfile уже подключён) | Включить после появления `cms_backup_last_success_timestamp_seconds` в Prometheus |
| Внешняя независимая точка проверки | Один VPS = одна точка отказа | Отдельный провайдер/сервис или ежедневный GitHub-чек (уже добавлен для потери хоста) |
| Lighthouse для production | Требуется настройка проверки для подтверждённого URL | Использовать `https://sreda.sielom.ru` |
| Keyless provenance | `workflow_dispatch` c guard `ENABLE_PROVENANCE`, включается решением по ADR 0006 | `ENABLE_PROVENANCE=true` + dispatch на main |
| Синтетическая проверка | Без `SREDA_SITE_URL` честно сообщает «проверка не настроена» | Задать `SREDA_SITE_URL` в окружении хоста после Q-1 (это не GitHub variable) |
| Манифест релиза | Готов как рецепт, но не входит в CI | `just release-manifest dist` после появления артефакта |
| Отчёт `release-readiness` | Вердикт зависит от флагов и артефакта | Пересчитать после merge и первой выкладки |
| Push-heartbeat бэкапа | Код поддержан, URL не задан | `CMS_BACKUP_PING_URL` в `~/.config/sreda-cms-backup/local.env` (HealthAPI/healthchecks.io/Uptime Kuma) |

Публикация MkDocs Pages уже включена (`ENABLE_DOCS_PAGES=true`): ежедневный `docs-check` идёт, вопрос по адресу и бюджету закрыт.

Q-1 для витрины закрыт 7 декабря 2026 года. DNS, HTTPS и ручной smoke
проверены из внешней сети. [Подробности проверки](DEPLOYMENT.md).

## Блокирующие зависимости

- **PR #16** — влит, `apps/site` в `main`; `build-site` больше не пропускается.
- **ENABLE_DEPLOY** — включён (`true`), секреты и переменные environment заданы; остался PR/merge CD-ветки.
- **ADR 0006** — финальное решение о хостинге за Ильёй; `--profile logs` уже запущен, активный gate v2 измеряет стоимость стека на shared-host.
- **#14** — независимый мониторинг и уведомления: Telegram-доставка подтверждена, правила ждут gate.

## Правила работы в этой ветке

1. `serv` — личный сервер пользователя, не используется и не трогается.
2. Работа продолжается в ветке `feat/cms-telegram-auth-redis-staging`; PR — после стабилизации CD/Valkey-части.
3. Версия Ильи авторитетна: `check_log_schema.py`, `justfile`, `ci.yml` и `CONTRIBUTING.md` взяты из PR #45.
4. Коммиты — conventional commits с подробным телом: вся контекстная информация в коммите, не в PR-описании.
5. Ничего не включаем в прод до адреса и явного решения: подготовка ≠ включение.
6. Чужие PR и ветки, особенно PR #16, не трогаются.

## Ссылки

- [Runbook](runbook.md) — выкладка, откат, бэкапы, инциденты.
- [Мониторинг](monitoring.md) — логи, метрики, статус алертов.
- [Локальная наблюдаемость](DEV-OBSERVABILITY.md) — контур на высоких портах.
- [Локальный PostgreSQL](DEV-API.md) — гейд CMS API без ручного контейнера.
- [Ротация секретов](SECRET-ROTATION.md) — PAT, Grafana, Postgres, Telegram, Kuma.
- [Шаблон инцидента](incidents/template.md) — влияние, хронология, корень проблемы и action items.
- [Ротация ключа бэкапов](BACKUP-KEY-ROTATION.md) — смена `age`-ключа и перешифрование бэкапов.
- `docs/resource-budget.md` — лимиты и gate включения метрик по ADR 0006 §4.
- [ADR 0005](adr/0005-observability-glitchtip.md) — логи и стек наблюдаемости.
- [ADR 0015](adr/0015-runtime-and-data-operations.md) — неизменяемые артефакты и операции.
- [Issue #9](https://github.com/Sreda-Media/sreda-media/issues/9) — эпик CI и выкладки.
- [Issue #14](https://github.com/Sreda-Media/sreda-media/issues/14) — эксплуатация и мониторинг.

## Идеи на потом

- Полноценная artifact provenance: cosign + attestations после появления реального артефакта.
- Alert-дрилл не только по Loki, но и по Grafana contact point с подтверждением доставки.
- Тонкая настройка порогов алертов по фактическим метрикам, а не на глаз.
- Dependabot/Renovate намеренно не добавляем: создают PR-флуд и мешают принятому trunk-based процессу.
- Kafka не возвращаем: при текущем объёме это лишняя операционная нагрузка.

## Порядок включения SLO-алертов

1. Пройти ресурсный gate: активный замер (~43 мин) с нагрузкой 2/5/10/15 RPS и log-burst, guard только по памяти. Сохранить `up`, `probe_success`, `probe_http_status_code` и маржинальную RAM стека.
2. Проверить Telegram одним тестовым сообщением contact point (критерий — ровно одно сообщение в нужном чате; Firing/Resolved не гоняем, чтобы не спамить).
3. После приёмки включить только `sreda-slo-fast-burn` и `sreda-slo-slow-burn` отдельным коммитом вместе с проверками. `sreda-backup-stale` ждёт метрику `cms_backup_last_success_timestamp_seconds`.
4. Записать дату, состояния обоих правил и идентификатор нового ресурсного замера.
