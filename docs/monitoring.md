# Мониторинг витрины и эксплуатация наблюдаемости (issue #14)

Документ описывает мониторинг доступности витрины, базовый контур логов
Grafana + Alloy + Loki и автоматическую доставку конфигураций наблюдаемости
на VPS (NFR-OPS-01, ADR 0005, ADR 0006, ADR 0007). Наблюдаемость Sreda —
самостоятельный стек.

## Состав

- **Uptime Kuma** — open source мониторинг доступности. Compose-файл:
  `deploy/uptime-kuma/docker-compose.yml` (Compose-проект
  `sreda-uptime-kuma`). Образ закреплён на проверенной версии `1.23.16` с
  digest. Слушает только `127.0.0.1:3001`; наружу
  публикуется через Caddy с HTTPS и basic auth (адрес и пароль задаются на
  VPS, в репозитории секретов нет). Telegram-уведомления работают через
  серверный proxy (`HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY`, `no_proxy`);
  домены витрины исключены из proxy и разрешаются через `host-gateway` на
  локальный Caddy/nginx, как и внешняя проба Prometheus.
- **Grafana + Alloy + Loki** — базовый контур логов из
  `deploy/observability/docker-compose.yml` (Compose-проект
  `sreda-observability`). Telegram contact point и правила alerting
  подключаются provisioning-файлами `telegram/contact-points.yml` и
  `telegram/policies.yml` в основном Compose-стеке; уведомления включаются
  серверным env и меткой `enabled="true"`.
- **Профиль `logs`** — Prometheus, node_exporter и blackbox_exporter.
  Внешняя проба `sreda-external` проверяет `https://sreda.sielom.ru`.
- **Внешняя точка проверки** — сам Uptime Kuma на том же VPS. Если VPS
  недоступен целиком, монитор тоже молчит. Для независимой проверки нужен
  второй провайдер или внешний сервис; до его появления outage VPS
  определяется по отсутствию heartbeat, а не по алерту.

## Первичная настройка Kuma

1. Открыть `http://127.0.0.1:3001` (через SSH-туннель или Caddy), создать
   администратора. Учётные данные хранить только на VPS.
2. Создать уведомление `Telegram` в согласованный чат. В настройках:
   - `Notification Name`: `telegram-sreda` (имя из `monitors.json`; если
     ранее было создано имя `sreda-site`, переименуйте уведомление, иначе
     синхронизация остановится с ошибкой отсутствия уведомления);
   - включить `Send resolved notifications`;
   - `Applied to` — оба управляемых монитора (их привязку выполняет
     синхронизация из `monitors.json`).
3. Дедупликация и защита от alert storm: задать `Retries = 2` перед алертом,
   интервал 60 с и лимит повторных уведомлений в настройках Kuma. Не создавать
   несколько копий одного монитора с разными именами: неоднозначное имя
   останавливает синхронизацию до внесения изменений.
4. Мониторы `sreda-main` (ожидается HTTP 200) и `sreda-404` (ожидается HTTP
   404) создаёт и обновляет автоматическая синхронизация из
   `deploy/uptime-kuma/monitors.json`. Ручное создание этих мониторов не
   требуется; существующие мониторы с теми же именами будут сопоставлены.

## Проверка работоспособности

1. Остановить Caddy или сервис витрины на 2–3 минуты → получить алерт
   «DOWN» в Telegram.
2. Поднять сервис → получить «UP» и убедиться, что повторных алертов нет.
3. В runbook зафиксировать время обнаружения и восстановления.

## Автоматическая CD наблюдаемости

### Архитектура и последовательность

Workflow `.github/workflows/observability-deploy.yml` имеет две задачи.

1. **`validate`** выполняется всегда (push в `main` по путям наблюдаемости,
   ручной запуск):
   - checkout с закреплённым SHA action и `persist-credentials: false`;
   - проверка обоих Compose-файлов с безопасными тестовыми значениями;
   - проверка YAML Grafana provisioning и Telegram, правил алертинга,
     мониторов и SLO;
   - сборка `observability.tar.gz` только из отслеживаемых Git-файлов
     `deploy/observability/**` и `deploy/uptime-kuma/**`, исключая `.env` и
     `.env.*` (кроме `.env.example`);
   - проверка архива тем же валидатором, что и на VPS;
   - расчёт SHA256 и отчёт в GitHub Actions summary;
   - интеграционный тест синхронизации Kuma против изолированного контейнера
     закреплённой версии.
2. **`deploy`** выполняется только при успешной валидации, для
   `github.ref == 'refs/heads/main'`, `vars.ENABLE_OBSERVABILITY_DEPLOY == 'true'`
   и события `push` либо ручного запуска с `dry_run=false`. Используется
   environment `observability-production`, общая concurrency-группа
   `observability-production` с `cancel-in-progress: false`. Перед
   применением проверяется, что SHA запуска остаётся актуальным относительно
   `main` по путям релиза; устаревший запуск не перезаписывает более свежий
   релиз.

На VPS архив передаётся по SSH через stdin в ограниченный forced-command
приёмник. Ключ CI не имеет shell, port forwarding, X11, agent forwarding и
PTY; приёмник отклоняет непустой `SSH_ORIGINAL_COMMAND` и работает только с
заранее разрешённой командой. Серверный приёмник:

- читает gzip-архив с лимитами: до 16 MiB сжатого, до 64 MiB
  распакованного, до 1024 записей, таймаут приёма 120 с;
- проверяет архив через Python `tarfile` до записи: запрещены абсолютные
  пути, `..`, symlink/hardlink, устройства, FIFO, дубликаты путей, строки
  вне `deploy/observability/` и `deploy/uptime-kuma/`, а также `.env` и
  `.env.*` на любой глубине кроме `.env.example`;
- берёт `flock`, формирует новый релиз в отдельном каталоге и проверяет
  обе конфигурации через `docker compose config`;
- сверяет SHA256 Compose-файлов с доверенным allowlist в
  `shared/deploy.json` (изменение привилегий, образов, host mounts и портов
  требует отдельного обновления доверенной серверной политики
  администратором);
- явно передаёт серверные `.env` через `--env-file`, сохраняет имена
  Compose-проектов, volumes, профиль `logs` и серверные overrides;
- атомарно переключает `current`, применяет
  `docker compose up -d --remove-orphans` только для управляемых проектов
  (пересоздание контейнеров происходит при смене bind mounts);
- проверяет Grafana (`/api/health`, состояние базы), Loki, Prometheus (когда
  активен профиль `logs`) и Kuma, проверяет отсутствие ошибок provisioning
  Grafana текущего запуска, сверяет alert rules (включая
  `sreda-slo-fast-burn` и `sreda-slo-slow-burn`), contact point
  `sreda-telegram`, загруженные дашборды, datasource и активную пробу
  `sreda-external` через API Grafana, затем синхронизирует мониторы Kuma;
- при любой ошибке возвращает предыдущий релиз, повторно применяет его
  Compose-конфигурацию и healthcheck; неудачный deployment завершается
  ненулевым кодом даже после успешного отката;
- не удаляет volumes и не запускает SQL-миграции; хранит последние 3
  успешных релиза.

### Расположение серверных конфигураций и секретов

Целевая структура на VPS (корень можно адаптировать при первичной настройке,
но пути фиксируются в `shared/deploy.json` и sudoers/authorized_keys):

```text
/srv/sreda/observability-cd/
├── bin/
│   ├── deploy-observability.sh
│   ├── observability_release.py
│   ├── check-grafana.py
│   ├── render-prometheus-config.py
│   ├── provision-uptime-kuma.sh
│   ├── sync-uptime-kuma.py
│   └── kuma-venv/                 # python-socketio, PyYAML; root-owned
├── shared/
│   ├── deploy.json                # проекты, profiles, env-file, allowlist SHA256, overrides
│   ├── observability/.env         # production-секреты Grafana/PostgreSQL/Telegram/proxy (0600)
│   ├── uptime-kuma/.env           # proxy для уведомлений Kuma, если нужен (0600)
│   ├── grafana-read-token         # токен чтения Grafana API (0600)
│   ├── kuma-sync.json             # локальный URL и учётные данные Kuma (0600)
│   └── overrides/
│       ├── observability.yml      # доверенный серверный Compose override
│       ├── alloy-config*.alloy    # копии из релиза для постоянного mount
│       ├── container-logs/        # symlink-фильтр логов, обновляется приёмником
│       └── prometheus.yml         # генерируется приёмником из релиза и шаблона
├── releases/
│   ├── baseline/                  # базовый релиз из действующих конфигураций
│   └── release-<...>/             # неизменяемые релизы (хранятся последние 3)
├── current -> releases/<new-release>
└── state/
    ├── deploy.lock
    ├── pending.json / previous.json
    ├── kuma-sync.json             # соответствие имён и ID мониторов Kuma
    ├── kuma-sync-journal.json     # журнал операций при отказе
    └── kuma-sync-failures.jsonl   # история частичных ошибок Kuma
```

Серверные `.env` остаются единственным источником production-секретов:
значения не попадают в Git, артефакт, логи и summary. Каталог, скрипты,
`bin/`, `releases/`, `shared/` и `state/` принадлежат `root`; файлы с
секретами имеют права `0600`. Деплой-пользователь не входит в группу
`docker` и не может изменять приёмник, `authorized_keys` или серверную
политику deployment.

### Первичная настройка VPS

1. **Read-only инвентаризация.** До включения CD сверить рабочие каталоги
   обоих стеков, фактические имена Compose-проектов и volumes, активные
   profiles и серверные overrides, bind mounts, версии Docker Compose,
   Grafana и Uptime Kuma, расположение `.env` (без вывода значений),
   настройки Grafana provisioning и Prometheus. Если доступа к VPS нет,
   выполнять инвентаризацию по этому чеклисту при первом подключении;
   значения из неё фиксируются в `shared/deploy.json`.
2. **Резервная копия.** Сохранить текущие конфигурации, дамп/volume Grafana
   и данные Kuma (`just backup-obs` или штатный backup VPS).
3. **Базовый релиз и структура.** Создать каталоги из схемы выше с
   владельцем `root`. Собрать `releases/baseline` из **действующих**
   конфигураций (с подпапками `deploy/observability` и
   `deploy/uptime-kuma`) и направить `current` на него. Сохранить имена
   существующих Compose-проектов и volumes, профиль `logs` и локальные
   настройки в доверенном `/srv/sreda/observability-cd/shared/overrides/observability.yml`.
   Для внешней пробы `sreda-external` хранить `prometheus.yml` не в Git, а
   генерировать из `prometheus.yml` релиза и
   `prometheus-external.yml.template` с `SREDA_SITE_URL`; приёмник пишет
   результат в `shared/overrides/prometheus.yml` при каждой выкладке и
   откате. Для Alloy приёмник также атомарно обновляет
   `shared/overrides/alloy-config*.alloy` и symlink-каталог
   `shared/overrides/container-logs` после пересоздания контейнеров, а затем
   пересоздаёт Prometheus/Alloy, чтобы постоянные bind mounts получили новый
   файл. Override монтирует эти пути и сохраняет внешнюю пробу, не теряя
   изменений базового `prometheus.yml`:

   ```yaml
   services:
     prometheus:
       ports: !reset []
       volumes:
         - type: bind
           source: /srv/sreda/observability-cd/shared/overrides/prometheus.yml
           target: /etc/prometheus/prometheus.yml
           read_only: true
     alloy:
       volumes: !override
         - /srv/sreda/observability-cd/shared/overrides/alloy-config.shared.alloy:/etc/alloy/config.alloy:ro
         - /srv/sreda/observability-cd/shared/overrides/container-logs:/container-logs:ro
         - /var/lib/docker/containers:/var/lib/docker/containers:ro
         - alloy-data:/var/lib/alloy/data
   ```

   На общем хосте туда же добавляются `!reset []` для публикации портов,
   которые нельзя занимать, и `extra_hosts` для имени из `SREDA_SITE_URL`
   (см. runbook). `shared/deploy.json` фиксирует политику deployment,
   например:

   ```json
   {
     "observability": {
       "project": "sreda-observability",
       "profiles": ["logs"],
       "env_file": "/srv/sreda/observability-cd/shared/observability/.env",
       "overrides": ["/srv/sreda/observability-cd/shared/overrides/observability.yml"],
       "compose_sha256": ["<sha256 разрешённого docker-compose.yml>"]
     },
     "uptime-kuma": {
       "project": "sreda-uptime-kuma",
       "profiles": [],
       "env_file": null,
       "overrides": [],
       "compose_sha256": ["<sha256 разрешённого docker-compose.yml>"]
     }
   }
   ```
4. **Серверные env.** Разместить действующие значения в
   `shared/observability/.env` (права `0600`, владелец `root`): секреты
   Grafana/PostgreSQL, Telegram, proxy и `SREDA_SITE_URL` (боевой
   `https://sreda.sielom.ru`, staging `https://staging.sreda.sielom.ru`).
   Для Kuma при необходимости создать `shared/uptime-kuma/.env` с теми же
   proxy-переменными; текущий Compose Kuma работает и без `.env`, поэтому в
   `deploy.json` для него допускается `null` или явный путь к этому файлу.
   В `shared/deploy.json` указать для каждого стека `project`, `profiles`,
   `env_file`, `overrides` и массив `compose_sha256` (SHA256 всех
   разрешённых Compose-файлов). Для наблюдаемости `env_file` обязателен.
5. **Приёмник и зависимости.** Скопировать из проверенного коммита в
   `bin/` скрипты `deploy-observability.sh`, `observability_release.py`,
   `check-grafana.py`, `render-prometheus-config.py`,
   `provision-uptime-kuma.sh`, `sync-uptime-kuma.py`, права
   `root:root`, `0755`/`0644`. Создать root-owned venv
   `bin/kuma-venv` и установить
   `scripts/requirements-observability-sync.txt` (`python-socketio`,
   `PyYAML`). Скрипты должны быть недоступны для записи деплой-ключу.
6. **Чтение Grafana API.** Создать в Grafana отдельный service account token
   с правами чтения alert provisioning, contact points и datasources;
   сохранить в `shared/grafana-read-token` (`0600`, `root`).
7. **Синхронизация Kuma.** В `shared/kuma-sync.json` (`0600`, `root`)
   указать `url` локального Kuma (`http://127.0.0.1:3001`), способ
   авторизации (`username`/`password` или web-токен `token`) и при
   необходимости `site_url`; рабочий `SREDA_SITE_URL` приёмник передаёт из
   серверного `.env`. Убедиться, что в Kuma уже создано уведомление
   `telegram-sreda`. Проверить авторизацию и план без записи:
   `sudo /srv/sreda/observability-cd/bin/provision-uptime-kuma.sh --dry-run /srv/sreda/observability-cd/current/deploy/uptime-kuma/monitors.json`.
   До включения CD выполнить интеграционный тест против изолированного
   контейнера той же версии Kuma (`just check-kuma-api`).
8. **SSH-доступ deployment.** Создать отдельного системного пользователя
   без группы `docker`, сгенерировать отдельную пару Ed25519. Публичный
   ключ добавить в `authorized_keys` только с forced command на приёмник
   через точный `sudo -n` и ограничениями:

   ```text
   command="/usr/bin/sudo -n /srv/sreda/observability-cd/bin/deploy-observability.sh",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty,no-user-rc ssh-ed25519 <PUBLIC_KEY> sreda-observability-cd
   ```

   В sudoers разрешить только этот точный вызов без аргументов и сохранить
   `SSH_ORIGINAL_COMMAND` для проверки в приёмнике:

   ```sudoers
   Defaults!/srv/sreda/observability-cd/bin/deploy-observability.sh env_keep += "SSH_ORIGINAL_COMMAND"
   sreda-observability-deploy ALL=(root) NOPASSWD: /srv/sreda/observability-cd/bin/deploy-observability.sh ""
   ```

   Проверить, что подключение с аргументами команды отклоняется, а
   forwarded ports/X11/agent/PTY недоступны.
9. **GitHub.** Создать Environment `observability-production` с ограничением
   Deployment branches только `main` и тремя секретами:
   `OBSERVABILITY_DEPLOY_SSH_KEY` (приватный ключ),
   `OBSERVABILITY_DEPLOY_SSH_TARGET` (`user@host`),
   `OBSERVABILITY_DEPLOY_SSH_KNOWN_HOSTS` (проверенный публичный ключ VPS).
   Убедиться, что в GitHub хранятся только эти SSH-данные; Grafana, Kuma,
   Telegram и PostgreSQL секреты остаются на VPS.
10. **Контрольное включение.** Выполнить ручной dry-run workflow, проверить
    содержимое артефакта и вывод валидации, проверить серверный приёмник на
    тестовом релизе (root-администратор:
    `sudo /srv/sreda/observability-cd/bin/deploy-observability.sh --dry-run < observability.tar.gz`),
    затем выставить переменную репозитория
    `ENABLE_OBSERVABILITY_DEPLOY=true`, выполнить ручной запуск с
    `dry_run=false`, подтвердить состояние Grafana, загрузку правил,
    работоспособность Kuma, совпадение контрольных сумм `.env` и сохранность
    Docker volumes. Повторить deployment и убедиться в отсутствии дубликатов
    и изменений.

### Синхронизация Uptime Kuma

`deploy/uptime-kuma/monitors.json` — декларация управляемых HTTP-мониторов
(интервал 60 с, `sreda-main` → 200, `sreda-404` → 404, уведомление
`telegram-sreda`). `scripts/sync-uptime-kuma.py` работает через Socket.IO
интерфейс веб-клиента закреплённой версии Kuma, не пишет в SQLite и:

1. валидирует JSON и подставляет серверный `SREDA_SITE_URL` (устаревшие
   домены проекта отклоняются);
2. авторизуется в локальном Kuma, получает существующие мониторы и
   уведомления;
3. сопоставляет управляемые мониторы по сохранённому ID из
   `state/kuma-sync.json`, при первом запуске — по уникальному имени;
   неоднозначное имя завершает операцию ошибкой без записи;
4. создаёт отсутствующие и обновляет только управляемые поля существующих
   (`name`, `type`, `url`, `interval`, `timeout`,
   `accepted_statuscodes`, `notificationIDList`, активность);
5. привязывает заранее настроенное Telegram-уведомление;
6. повторно читает состояние и сравнивает с декларацией, сохраняет
   соответствие имён и ID.

Повторный запуск не создаёт дубликаты; мониторы вне декларации и их история
сохраняются; удаление монитора из JSON не удаляет его в Kuma. При частичной
ошибке в `state/kuma-sync-journal.json` сохраняется журнал операций,
предыдущие настройки управляемых мониторов восстанавливаются, а созданный
новый монитор ставится на паузу с сохранением ID. Режим `--dry-run`
показывает план без записи в Kuma. Приёмник вызывает синхронизацию с
`--apply` после healthcheck и проверки Grafana; ошибка синхронизации
запускает общий откат релиза.

### Grafana provisioning и проверки

После каждой выкладки приёмник проверяет `/api/health` (база `ok`),
отсутствие ошибок provisioning в логах Grafana текущего запуска, наличие
ожидаемых UID alert rules (включая `sreda-slo-fast-burn` и
`sreda-slo-slow-burn`), contact point `sreda-telegram`, наличие
загруженных дашбордов, доступность datasource `loki` и `prometheus`,
а при активном профиле `logs` — активную
и здоровую пробу `sreda-external` в Prometheus. Тестовые
Telegram-сообщения при deployment не отправляются.

### Ручной dry-run и принудительная выкладка

- Ручной запуск workflow по умолчанию имеет `dry_run=true` и не подключается
  к VPS: выполняются валидация, упаковка, проверка архива и SHA256.
- Для принудительной выкладки из `main` нужны
  `ENABLE_OBSERVABILITY_DEPLOY=true` и ручной запуск с `dry_run=false`.
- Локальные проверки без production-секретов:

  ```bash
  just check-observability-deploy
  just check-observability-compose
  just check-alerts check-alert-runbooks check-slo check-uptime
  just check-kuma-api
  ```
- План синхронизации Kuma без записи:

  ```bash
  sudo /srv/sreda/observability-cd/bin/provision-uptime-kuma.sh --dry-run /srv/sreda/observability-cd/current/deploy/uptime-kuma/monitors.json
  ```

### Диагностика отказа и ручной rollback

При ошибке workflow показывает этап сбоя: валидацию, SSH-приём, распаковку,
проверку Compose, healthcheck, Grafana provisioning или синхронизацию Kuma.
Приёмник автоматически возвращает предыдущий релиз и повторно применяет его
Compose-конфигурацию с healthcheck; неудачный deployment всё равно
завершается ненулевым кодом. Если автоматический откат не завершился или
нужно вернуть релиз вручную, администратор VPS выполняет от имени `root`:

```bash
sudo /srv/sreda/observability-cd/bin/deploy-observability.sh --rollback
readlink -f /srv/sreda/observability-cd/current
```

Проверьте `state/pending.json` и `state/previous.json`, журналы
`state/kuma-sync-journal.json` и `state/kuma-sync-failures.jsonl`, затем
health сервисов и состояние мониторов Kuma. Пока проблема не устранена,
отключите автоматическую выкладку переменной
`ENABLE_OBSERVABILITY_DEPLOY=false` (или удалите её). Валидация в workflow
продолжит работать, а production deployment будет пропускаться.

### Обновление серверного приёмника администратором

GitHub-ключ не может обновлять приёмник и серверную политику. Обновление
выполняет администратор VPS из проверенного коммита: скопировать скрипты в
`/srv/sreda/observability-cd/bin/`, выставить `root:root` и безопасные
права, обновить зависимости `bin/kuma-venv` из
`scripts/requirements-observability-sync.txt`, проверить `bash -n` и
локальные тесты, затем прогнать `--dry-run` на подготовленном архиве.
При согласованном изменении `docker-compose.yml` администратор заранее
добавляет новый SHA256 в `shared/deploy.json`; без этого deployment
отклоняется. Старый приёмник и политика остаются неизменными до ручного
обновления администратором.

## Ресурсы

Каждый дополнительный compose-сервис добавляет потребление RAM/CPU; Kuma
лёгкий (SQLite, без отдельной БД). Фактические цифры записать в runbook
после пробного запуска на VPS. Бюджет инфраструктуры — ≤500 ₽/мес (PRD, NFR-COST-01).

## Включённый базовый контур логов

Базовый контур **включён по умолчанию** в
[deploy/observability/docker-compose.yml](../deploy/observability/docker-compose.yml):
Loki, Alloy и Grafana поднимаются командой
`docker compose -f deploy/observability/docker-compose.yml up -d`. Alloy забирает
access-логи Caddy и stdout/stderr всех контейнеров без сэмплирования; Loki хранит
их 30 дней с ограниченной кардинальностью меток. Схема SQL
(../deploy/observability/schema.sql), дашборд
(../deploy/observability/grafana-dashboards/overview.json) и проверка контракта
(../scripts/check_log_schema.py) остаются на месте.

Никому из разработчиков не нужно запускать этот compose: приложение по-прежнему
пишет JSON в stdout, без Kafka-клиентов и новых обязательных переменных. Контракт
логов проверяется в CI отдельным path-aware job `log-schema` внутри того же
обязательного статуса `ci` (локально — `just check-logs` в составе `just verify`),
поэтому новый отдельный статус не вводится. Prometheus, node_exporter и PostgreSQL
остаются под `profiles` и включаются только по ресурсам VPS. GlitchTip для стенда
CMS входит в `deploy/host/docker-compose.prod.yaml` под профилем `errors` и
включается через `COMPOSE_PROFILES=errors`.

В прод обязательно переопределить `GRAFANA_ADMIN_PASSWORD` и остальные секреты
переменными окружения; значения в репозитории — только для локального запуска.
Все порты слушают `127.0.0.1` и публикуются через Caddy.

Grafana provisioning лежит в подпапках
`deploy/observability/grafana-provisioning/{datasources,dashboards,alerting}/`.
Оба SLO-дашборда используют `sreda-external`. Telegram contact point и
политики входят в основной Compose-файл, отдельный файл не требуется;
маршрут принимает только `enabled="true"`. Постоянные уведомления двух
burn-rate правил включены 08.12.2026 после ресурсного gate и проверки доставки
в чате (health: ok, state: inactive). Порядок выкладки и репетиции приведён
в [runbook](runbook.md). Бэкап PostgreSQL/Grafana и восстановление описаны
в [runbook](runbook.md) (этап 0.2).

Локальный контур для разработчиков с высокими портами и отдельными volume описан в
[DEV-OBSERVABILITY.md](DEV-OBSERVABILITY.md): он не монтирует системные логи и не
конфликтует с рабочими сервисами. Аудиты зависимостей и SBOM идут в отдельном
неблокирующем workflow `supply-chain.yml` и не влияют на обязательный статус `ci`.
Репетиция алертов — `just alert-drill` (статическая проверка плюс тестовая запись в
Loki, если он поднят), здоровье запущенного контура — `just obs-health` (только
чтение). Обе команды не входят в `verify` и не включают отключённые правила.
Подпись артефакта через cosign вызывается в `site-build.yml` **неблокирующим**
шагом (`continue-on-error: true`) и ждёт реального адреса/OIDC; в `verify` не
входит, без cosign честно пропускается. Ночной `backup-drill.yml` (DRY_RUN) и
ежедневный `docs-check` (`mkdocs build --strict` без публикации) работают вне
обязательного статуса `ci`. Для локального CMS API добавлен PostgreSQL 18 на
127.0.0.1:55432 (`just api-db-up` / `just api-db-down`, см.
[DEV-API.md](DEV-API.md)); в CI рецепт пропускается и используется сервис из
`cms-api.yml`. Личный сервер автора (`serv`) не используется.

Еженедельная репетиция алертов (`alert-drill.yml`, по понедельникам) проверяет
provisioning и при поднятом Loki пишет тестовое событие, не включая правила и не
отправляя уведомления. Smoke витрины (`just smoke <url>`) проверяет 200 на
главной, 404 на несуществующей странице и, если задан `SREDA_SMOKE_MARKER`,
маркер контента; вызывается после реальной выкладки из `deploy.yml` и ждёт
Q-1/PR #16. Strict-сборка документации (`just docs-build`) теперь входит в
`just verify`, но не публикует Pages. Docker Compose/hadolint и dependency
review/OSV идут в неблокирующих workflow `supply-chain.yml` и
`dependency-review.yml` и не меняют обязательный статус `ci`.
