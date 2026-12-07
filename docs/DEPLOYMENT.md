# Выкладка статической витрины

Документ описывает минимальный проверенный контур для issues #7 и #9. Схема соответствует ADR 0006 (VPS + Caddy) и ADR 0015 (неизменяемые артефакты, атомарное переключение указателя).

## Состав

- `dist/` — результат сборки Astro (`pnpm --filter site build`);
- `current` — symlink на активный релиз, который отдаёт Caddy;
- `releases/<UTC-метка>/` — неизменяемые копии артефактов;
- `releases/.previous` — путь к предыдущему релизу для отката.

## Требования к артефакту

Обязательны `index.html` и `404.html`. Отсутствие любого из них останавливает выкладку до переключения `current` (проверка в `scripts/deploy-static.sh`).

## Команды

Все команды выполняются из корня репозитория на VPS пользователем, имеющим доступ к каталогу выкладки.

```bash
# 1. Сборка и валидация контента (одна команда для чистого checkout)
uvx --from rust-just just build-site

# 2. Выкладка: копирует dist/ в releases/<UTC>, затем атомарно меняет current
scripts/deploy-static.sh deploy dist /srv/sreda/releases /srv/sreda/current

# 3. Проверка после выкладки
scripts/deploy-static.sh verify https://sreda.sielom.ru

# 4. Откат к предыдущему релизу
scripts/deploy-static.sh rollback /srv/sreda/releases /srv/sreda/current
scripts/deploy-static.sh verify https://sreda.sielom.ru
```

Caddy должен раздавать `/srv/sreda/current`, а не самый свежий каталог вручную: тогда переключение указателя — единственное изменение, которое нужно сделать для релиза или отката.

## Тестовый адрес

До закрытия Q-1 с Артёмом используется тестовый хост; Production-домен `sreda.sielom.ru` не переключается без решения Ильи (ADR 0006). Для проверки #7 публикуются две различимые сборки, проверяются главная и 404, затем показывается откат к первой.

## Секреты

Build-токены и ключи не должны попадать в статический артефакт (ADR 0015). Проверка секретов в истории — `just secrets` (gitleaks); в CI задачи выполняются с минимальными `permissions: contents: read`.

## Ограничения

- Откат возвращает только предыдущий релиз; более старые релизы удаляются по отдельной политике хранения.
- Скрипт не перезапускает Caddy: конфигурация раздачи `current` создаётся заранее и не меняется при выкладке.
- Проверка `verify` констатирует доступность с того узла, где запущена; доступность из российских домашних и мобильных сетей проверяется отдельно (issue #8).

## Подготовка стенда CMS 0.2

Compose поднимает CMS API, PostgreSQL, Valkey и Caddy на общем origin с витриной.
Пути `SITE_ROOT` и `CMS_WEB_ROOT` указывают на каталоги готовых артефактов на
хосте. Сборка `pnpm build:cms` создаёт артефакт CMS в `apps/cms-web/dist`
с базовым путём `/cms/`. Данные PostgreSQL 18 хранятся в именованном томе
`cms-pg-data`, смонтированном в `/var/lib/postgresql`.

В `deploy/host` подготовьте параметры Compose и путь к prod-env Django
(`CMS_API_ENV_FILE`). Укажите в `SREDA_SITE_HOST` хост того же HTTPS origin,
который передаётся при рендере. Настройте доступ к Telegram через BotFather
и разместите секреты в окружении. Для корреляции Caddy и Django установите
`DJANGO_TRUSTED_REQUEST_ID_PROXY_IP` после проверки непосредственного IP Caddy.
Для Valkey задайте в закрытом Compose `.env` случайный hex-пароль
`CMS_THROTTLE_REDIS_PASSWORD` из `openssl rand -hex 32` (имя переменной сохранено
для совместимости с уже настроенными стендами). Staging CD генерирует пароль при
первой выкладке, в том числе для уже созданного окружения. Compose передаёт API
`CMS_THROTTLE_REDIS_URL` со схемой `redis://` — это протокол, а не выбранный
сервер. Valkey доступен только в выделенной сети и сохраняет счётчики в томе
`cms-valkey-data`. При переходе с прежнего тома `cms-redis-data` счётчики не
переносятся: их TTL не больше минуты. После успешной выкладки старый том можно
удалить.

Выполните команды из `deploy/host` на отдельном стенде с Docker.

```bash
python3 render-cms-caddy.py "https://$SREDA_SITE_HOST" > Caddyfile.cms
caddy validate --config Caddyfile.cms --adapter caddyfile
docker compose -f docker-compose.prod.yaml config --quiet
docker compose -f docker-compose.prod.yaml build cms-api
docker compose -f docker-compose.prod.yaml up -d --wait postgres valkey
docker compose -f docker-compose.prod.yaml run --rm cms-api python manage.py migrate --noinput
docker compose -f docker-compose.prod.yaml up -d
```

Образ собирается с зависимостями из `uv.lock` и готовой статикой Django.
CI проверяет сборку образа и конфигурацию Django в контейнере. Для выкладки
с готовым образом укажите его тег в `CMS_API_IMAGE` и загрузите из реестра.
Перед подключением сотрудников подтвердите DNS и HTTPS (PRD Q-1), AC-6
с реальным BotFather и отсутствие контрольных значений `code`, `state` и
`error_description` в stdout Caddy и Loki.

При сбое Valkey три операции входа и приглашений возвращают `503`. Проверяйте
состояние сервиса `valkey` и события `auth_throttle_unavailable` в логах CMS.
`/readyz` и действующие сессии остаются доступны. После восстановления Valkey
лимиты возобновляются без перезапуска API. При переходе с локального кэша
начинается новое минутное окно. Если откатываетесь на образ с локальными
счётчиками, оставьте одну реплику API до повторной выкладки.

### GlitchTip в контуре CMS

Трекер исключений (ADR 0020) входит в `docker-compose.prod.yaml` под профилем
`errors`: обычный `up -d` поднимает только CMS, а `--profile errors` или
`COMPOSE_PROFILES=errors` включает GlitchTip. В `deploy/observability` тот же
профиль остаётся для отдельного контура. У GlitchTip
отдельные PostgreSQL, пользователь и том `glitchtip-pg-data`; события хранятся
14 дней. Синхронной зависимости нет: `cms-api` не имеет `depends_on` на
трекер, и его отказ не влияет на `/readyz`. На одном хосте выбирайте один
контур: GlitchTip из prod-compose или из `deploy/observability`, иначе оба
займут `127.0.0.1:8000`.

В `deploy/host/.env` задайте параметры трекера и включите профиль на стенде:

```bash
COMPOSE_PROFILES=errors
GLITCHTIP_DB_PASSWORD=$(openssl rand -hex 24)
GLITCHTIP_SECRET_KEY=$(openssl rand -hex 32)
GLITCHTIP_PORT=8000
GLITCHTIP_DOMAIN=http://127.0.0.1:8000
```

Порт публикуется только на `127.0.0.1`; UI открывается через SSH-туннель.
После `up -d` создайте первого пользователя и проект CMS:

```bash
ssh -L 8000:127.0.0.1:8000 user@host
# затем http://127.0.0.1:8000 → регистрация и проект CMS
```

DSN из UI содержит host `127.0.0.1:8000`, который из контейнера `cms-api`
недостижим. Замените host на имя сервиса в сети Compose и положите строку в
файл, на который указывает `CMS_API_ENV_FILE` (по умолчанию `./cms-api.env`):

```bash
SENTRY_DSN=http://<public-key>@glitchtip:8000/<project-id>
```

Пересоздайте API и проверьте приём событий:

```bash
docker compose -f docker-compose.prod.yaml up -d cms-api
# вызовите тестовый 500 и сверьте request_id с request_finished в Loki
```

Пустой `SENTRY_DSN` отключает отправку. Ресурсный замер и smoke-проверка
описаны в [runbook](runbook.md#cms-glitchtip).

### Стенд за Nginx

Для хоста, на котором Nginx уже принимает публичные `80/443`, используйте
`docker-compose.nginx.yaml` вместе с основным Compose-файлом. Caddy
публикуется на `127.0.0.1:18080`. Django и PostgreSQL доступны внутри
Docker-сети. Nginx завершает TLS и задаёт `X-Real-IP` по адресу клиента,
а Caddy передаёт Django исходную схему HTTPS. Этот режим рассчитан на
доверенных локальных пользователей хоста с доступом к loopback.

1. Проверьте с внешней сети, что DNS стенда ведёт на публичный вход Nginx.
   При входе через NAT или внешний прокси используйте адрес этого входа.
2. Подключите `nginx/staging.http.conf` к конфигурации Nginx при условии,
   что для hostname ещё нет HTTP-блока. Создайте `/var/www/sreda-acme`,
   выполните `nginx -t` и перечитайте конфигурацию. Проверьте, что
   файл из `/var/www/sreda-acme/.well-known/acme-challenge/` доступен
   по публичному HTTP. Выпустите сертификат командой
   `certbot certonly --webroot -w /var/www/sreda-acme -d staging.sreda.sielom.ru`.
3. Подключите `nginx/staging.https.conf` после получения сертификата. Снова
   проверьте `nginx -t` перед перечитыванием конфигурации. Проверьте,
   что автообновление сертификата включает перечитывание Nginx.
4. Из `deploy/host` выполните команды ниже. Укажите
   `SREDA_SITE_HOST=staging.sreda.sielom.ru` в окружении Compose.

```bash
python3 render-cms-caddy.py --behind-nginx https://staging.sreda.sielom.ru > Caddyfile.cms
compose=(docker compose -p sreda-cms-staging -f docker-compose.prod.yaml -f docker-compose.nginx.yaml)
"${compose[@]}" config --quiet
"${compose[@]}" build cms-api
"${compose[@]}" run --rm cms-api python manage.py migrate --noinput
"${compose[@]}" up -d
```

С внешней машины проверьте `curl -fsS https://staging.sreda.sielom.ru/healthz`
и `/readyz`, затем откройте `/cms/login`. Перед добавлением сотрудников
проверьте синтетические параметры callback также в логах внешнего Nginx.

### CD стенда и временная ссылка

Workflow `Deploy CMS staging` запускается вручную после проверки CMS API.
Он собирает витрину и CMS, передаёт релиз по SSH и ждёт публичные smoke-проверки.
В GitHub Environment `cms-staging` задаются переменные
`CMS_STAGING_SSH_TARGET` (`user@host`), `CMS_STAGING_ORIGIN` и секреты
`CMS_STAGING_SSH_KEY`, `CMS_STAGING_KNOWN_HOSTS`. Ключ для CD и проверенный
ключ хоста задаются отдельно. Серверный скрипт хранит параметры и уникальные
тестовые секреты в `~/sreda-cms-staging/.env`, снимает логический бэкап
перед миграциями и выкладывает релизы в отдельных каталогах.

Для стенда `cms.sr3da.ru` используйте `CMS_STAGING_ORIGIN=https://cms.sr3da.ru`
и `CMS_STAGING_EDGE=--behind-nginx`. Приватный ключ из Environment должен
соответствовать отдельному открытому ключу в `authorized_keys` пользователя
выкладки. В `CMS_STAGING_KNOWN_HOSTS` укажите проверенную строку хост-ключа
для адреса из `CMS_STAGING_SSH_TARGET`. Перед первым ручным запуском
workflow должен присутствовать в ветке по умолчанию.

Перед возвратом предыдущего образа проверяйте его на текущей схеме и
данных, которые мог записать новый релиз. Образ до Telegram auth
(`4822808`) запускается на мигрированной схеме, но возвращает `500`
на списке пользователей при наличии роли `editor`. Для этого перехода
одних healthcheck недостаточно для решения об откате. Бэкап проверяйте
восстановлением в отдельную БД.

Для временного теста доступа можно использовать Cloudflare Quick Tunnel к
`http://127.0.0.1:18080`. В этом случае передайте выданный HTTPS-адрес
как origin и установите `--behind-cloudflare-tunnel`.
Для временного HTTPS-адреса через Pinggy укажите
`--behind-https-tunnel`. Такие ссылки предназначены для
демонстрации с синтетическими данными. Для приёмки Telegram-входа используйте
согласованный HTTPS origin, тестовые секреты и точный callback URL из BotFather.


### GitHub Actions staging acceptance

Both jobs run on main and share the staging concurrency group. For the site,
configure SITE_STAGING_SSH_TARGET, SITE_STAGING_SSH_KEY and
SITE_STAGING_KNOWN_HOSTS in the site-staging environment. The CMS uses its
own key in cms-staging. Pin the server host key in both environments.

Before the first CMS dispatch, copy the site directory mounted by the running
Caddy into a release below ~/sreda-cms-staging/site/releases, compare the
trees and create site/current as a relative link to that copy. The CMS
dispatch moves Caddy to the parent mount. Subsequent CMS releases preserve
the site selected by the static workflow.

1. Dispatch cms-staging.yml with rollback_drill=true. After migrations and
   smoke, the drill restores a fresh dump in an isolated PostgreSQL container,
   tests an authenticated editor listing using the prior image, switches the
   API and CMS frontend back, runs public smoke and restores the candidate.
2. Dispatch deploy.yml with dry_run=true to verify the transfer and checksum.
3. Dispatch with dry_run=false to switch the static release. Check the public
   HTML digest and 404 response in the run log.
4. Dispatch with dry_run=false and rollback=true to verify the previous site,
   then dispatch the accepted SHA from main again to restore the release.
