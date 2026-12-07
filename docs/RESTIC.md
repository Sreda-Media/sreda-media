# Restic-бэкапы (issue #70)

Черновой контур резервного копирования PostgreSQL и медиа через `restic`.
Старые `backup-observability.sh` / `restore-observability.sh` остаются на месте до
полной миграции и отдельного решения; этот PR их не меняет.

## Переменные окружения

- `RESTIC_REPOSITORY` — путь или URL хранилища;
- `RESTIC_PASSWORD` — пароль репозитория;
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`;
- `MEDIA_DIR` — каталог медиа (по умолчанию `/srv/sreda/media`);
- `RESTORE_TARGET` — изолированный каталог восстановления;
- `RESTIC_SNAPSHOT` — `latest` или явный ID snapshot.

Секреты передаются только через окружение; в репозитории остаются только имена
переменных.

## Команды

```bash
DRY_RUN=1 just restic-backup              # только план
just restic-backup                        # pg_dump + restic backup + forget --prune
DRY_RUN=1 just restic-restore             # только план
just restic-drill                         # синтетический цикл без БД и сети
```

## Проверка

`restic-drill` создаёт временное хранилище, делает backup, список snapshot,
restore и `forget --prune`, затем сравнивает содержимое. При отсутствии `restic`
скрипт честно возвращает `SKIP` (exit 3) и не делает вид, что проверка прошла.

Реальный restore в целевой каталог требует `CONFIRM=1`; без него выполняется
только проверка дампа через `pg_restore --list`.

`does_not_prove`: доступность провайдера хранилища, корректность ключей в проде,
RTO/RPO, согласование с ADR 0006 §4.
