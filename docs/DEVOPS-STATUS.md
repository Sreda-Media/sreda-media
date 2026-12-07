# DevOps — текущий статус

> **Актуально на:** 2026-12-08 (по состоянию `main`)  
> **Ответственный:** Костян (Zisvit), DevOps  
> **Принцип:** готовим заранее, включаем только когда объект, адрес и доступы существуют.

Короткий срез DevOps-состояния репозитория: что реально есть в `main`, что
проверяется, что открыто PR’ами, и что блокирует production-включение. Полные
процедуры — в [Runbook](runbook.md), [Мониторинге](monitoring.md),
[DEPLOYMENT](DEPLOYMENT.md) и [Release readiness](#release-readiness).

## Фактическое состояние

| Область | Состояние | Комментарий |
| --- | --- | --- |
| Ветка `main` | OK | Последние изменения: #118 (MCP/AGENTS), #101 (артефакт tar), #84 (ADR 0016), #82 (MkDocs public scope), #74 (lifecycle/ops). |
| Статическая витрина | OK в репо | `apps/site` в `main` (PR #16 смержен), сборка `pnpm --filter site build` → `apps/site/dist/`. Публичный production URL ещё не подтверждён. |
| CMS API/Web | Частично | Код и dev/CI контуры есть; staging/prod выкладка и ручные проверки — по задачам Ильи (#110, #113, #117). |
| CI | OK (обязательный `ci`) | В `ci` входят: conventions, config-lint, secrets, ops-checks, tests/cms-api/log-schema/site-build по применимости. |
| Deploy workflow | Подготовлен, выключен | `.github/workflows/deploy.yml`: `dry_run=true` по умолчанию, реальный deploy только при `ENABLE_DEPLOY=true` и ручном запуске. |
| Docs Pages | Подготовлен | `.github/workflows/docs-pages.yml` есть; публикация/подтверждённый прогон зависят от policy/секретов GitHub Pages. |
| Preview/hosting | Решение принято | ADR 0016: VPS + Caddy. Vercel не используется для командного preview/production (см. `vercel-preview-research.md`, #23). |
| HTTPS/Caddy | Частично | Шаблон `deploy/host/Caddyfile.template` есть (ACME через Caddy при реальном домене). Авто-render/локальный self-signed HTTPS — в PR #129/#122. |
| Observability | Локально/шаблоны готовы | Compose/конфиги Loki/Alloy/Grafana/Prometheus/GlitchTip/Uptime Kuma есть. Реальное включение зависит от ресурса, адреса и секретов. |

## Открытые DevOps PR (Zisvit)

| PR | Ветка | Суть | Статус CI на момент обновления |
| --- | --- | --- | --- |
| #121 | `devops/obs-just-recipes` | `obs-up/down`, `uptime-up/down` рецепты + docs | Блокеры вне diff: OSV + full-history secrets на `main` |
| #122 | `devops/local-https-caddy` | Локальный self-signed HTTPS preview (`apps/site/dist`) | Блокеры вне diff: OSV + full-history secrets на `main` |
| #123 | `devops/k6-smoke-main` | k6 smoke сценарии/скрипт/рецепты/docs | Блокеры вне diff: OSV + full-history secrets на `main` |
| #124 | `devops/restic-main` | Restic backup/restore/drill scripts + docs | Блокеры вне diff: OSV + full-history secrets на `main` |
| #125 | `devops/uptime-kuma-main` | `.env.example` и docs для Kuma | Блокеры вне diff: OSV + full-history secrets на `main` |
| #126 | `devops/obs-profiles-main` | `obs-stack-*` и `glitchtip-*` рецепты | Блокеры вне diff: OSV + full-history secrets на `main` |
| #128 | `devops/fix-check-ports` | `check_ports.py` понимает `${VAR:-PORT}` | Блокеры вне diff: OSV + full-history secrets на `main` |
| #129 | `devops/auto-https-caddy` | Render Caddyfile + `{{SREDA_ACME_EMAIL}}` + docs | Блокеры вне diff: OSV + full-history secrets на `main` |
| #130 | `devops/secrets-pr-scope` | Gitleaks сканирует только коммиты PR (full-history остаётся для push/main) | `ci` зелёный |

Примечание: PR #130 чинит full-history secrets-блокер для PR; после его merge
остальные DevOps PR нужно перебазировать. OSV остаётся отдельным блокером
(см. PR #120).

## Release readiness

Скрипт: `scripts/release_readiness.py` (read-only). Он проверяет:

- чистоту git-дерева и текущий HEAD;
- наличие артефакта `dist/` (`index.html`, `404.html`, `artifact.tar.gz`, `artifact.sha256`, опционально cosign);
- значения флагов `ENABLE_DEPLOY`, `ENABLE_DOCS_PAGES`, `ENABLE_PROVENANCE`, `SREDA_SITE_URL` (задан/пусто, без вывода значений);
- что SLO-алерты выключены (`labels.enabled: "false"`);
- состояние PR #16;
- наличие подтверждённых прогонов (`ci`, `deploy`, `docs-pages`) на `main`;
- наличие обязательных docs;
- что QA/адреса заданы через переменные/плейсхолдеры, без хардкода.

Ожидаемый текущий вердикт: **NO-GO** (нет production артефакта/флагов/адреса,
deploy run не подтверждён). Это нормальное состояние до включения.

## Что проверено локально (точечно)

- `python3 scripts/check_host_config.py` — OK.
- `python3 scripts/check_runbook_commands.py` — OK.
- `python3 scripts/check_ports.py` — OK на ветке с #128; на `main` до merge нужен фикс.
- `python3 scripts/release_readiness.py` — запускается, отдаёт фактический NO-GO.
- `uvx --from mkdocs-material==9.8.2 mkdocs build --strict` — для docs-веток.
- `bash -n` / dry-run для shell-скриптов.
- Локальный Caddy smoke: `/` → 200, `/missing-page` → 404 (кастомная страница) при корректном монтировании `apps/site/dist/`.

Полный `just verify` локально не запускался в этом окружении (нет части инструментов: `just/caddy/gitleaks/cosign`).

## Блокеры (актуально)

### Внешние / серверные

- **#108 / #83** — DNS/домен/порты 80/443/публичный HTTPS (владелец зоны/Артём + VPS).
- **#109 / #110** — реальный CD выкладки сайта/CMS на целевой хост.
- **#111 / #112** — Loki `/ready` 503 и подтверждение AC-6 по Telegram OIDC логам.
- **#113 / #114 / #115 / #116** — GlitchTip, ресурсный gate, Grafana alerting, Telegram delivery.
- **#117** — offsite PG backup + restore.
- **#103–#105 / #107** — Kuma monitor, smoke+Lighthouse, keyless provenance, решение по Umami.

### Репозиторные

- **PR #120** — OSV/зависимости (блокирует CI по OSV).
- **PR #130** — фикс full-history gitleaks (нужен merge в `main`).
- После merge #130/#120 — перебазировать DevOps PR и пересмотреть зелёность CI.

## Не включать по умолчанию

- `ENABLE_DEPLOY=true` / реальный deploy — только после адреса, готового артефакта и проверки.
- `ENABLE_DOCS_PAGES=true` — только осознанным решением.
- Prometheus/blackbox (`--profile logs`), GlitchTip (`--profile errors`) — только после ресурсного gate (ADR 0006 §4, #114).
- SLO-алерты — только после реального объекта мониторинга, контакта и отдельного коммита включения.
- Ключи/секреты/токены — только в секрет-хранилищах/переменных окружения, не в git.

## Ссылки

- [Runbook](runbook.md)
- [Мониторинг](monitoring.md)
- [DEPLOYMENT](DEPLOYMENT.md)
- [Vercel preview research](vercel-preview-research.md)
- [ADR 0015](adr/0015-runtime-and-data-operations.md)
- [ADR 0016](adr/0016-preview-and-hosting-on-vps-caddy.md)
- [Issue #102](https://github.com/Sreda-Media/sreda-media/issues/102) — эпик production-приёмки
- [Issue #106](https://github.com/Sreda-Media/sreda-media/issues/106) — актуализация release-readiness/статус-доков
