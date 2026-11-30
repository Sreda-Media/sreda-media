# ADR 0019: Ошибки HTTP API и связь с журналом запроса

## Дата: 29-11-2026

## Статус: Accepted

**Владелец решения** — Илья (`@Cewerty`). Утверждено 01-12-2026.

## Контекст

React и Astro нужны стабильный тип ошибки, привязка ошибки поля к форме и номер обращения в поддержку. Исключения Django, DMR и драйвера БД могут содержать введённые значения. Основания решения — NFR-SEC-02/03, NFR-OPS-01 и NFR-MAINT-01. [ADR 0018](0018-domain-and-application-errors.md) · [Спецификация HTTP-логов](../specs/cms-runtime-config-and-logging.md)

## Решение

Каталог `ErrorCode` задаёт полные URN действующих типов для ответа и журнала. Дополнительные поля размещаются на верхнем уровне объекта. Операция с расширенным ответом объявляет его отдельной схемой в OpenAPI. У `validation-failed` массив `errors` содержит как минимум один элемент.

Все ошибки под `/api/v1/` возвращают `application/problem+json`, включая отказ при подборе формата по `Accept`. CMS заполняет `type` (URN с префиксом `urn:cms:error:`), `title` и `detail` (публичный русский текст), `status` (число), `request_id` (значение `X-Request-Id`) и `instance` (`urn:uuid:<request_id>`). Расширения определены для конкретных типов. Проверка полей добавляет `errors` со списком объектов `{loc, msg, code}`. Путь начинается с части запроса, например `["body", "password"]`. Значения полей, текст исключения и диагностические сообщения PostgreSQL закрыты. [RFC 9457 §3](https://www.rfc-editor.org/rfc/rfc9457.html#section-3)

| Событие | HTTP | Суффикс type | Расширение или заголовок | Уровень request_finished |
| --- | --- | --- | --- | --- |
| Повреждённое JSON-тело или ошибка разбора запроса | 400 | malformed-request | — | INFO |
| Валидный JSON либо параметры запроса нарушают входную схему | 422 | validation-failed | errors | INFO |
| Запрещённое назначение роли | 403 | role-assignment-forbidden | — | WARNING |
| Отказ в правах Django | 403 | permission-denied | — | WARNING |
| Отказ проверки CSRF | 403 | csrf-failed | security_event=true в логе | WARNING |
| Ресурс или маршрут отсутствует | 404 | not-found | — | INFO |
| Метод запрещён | 405 | method-not-allowed | Allow | INFO |
| Формат успешного ответа недоступен | 406 | not-acceptable | — | INFO |
| Username занят | 409 | username-already-exists | — | WARNING |
| Неожиданное исключение или нарушение схемы ответа сервером | 500 | internal-error | — | ERROR |

Диспетчер по типу исключения выбирает публичную семантику. DMR валидирует JSON перед выдачей. Django завершает ответ в том числе при ошибке маршрутизации и добавляет идентификаторы. Для каждого ответа с проблемой единственное событие `request_finished` содержит `problem_type`, `level` и тот же `request_id`. При сбое с доступным traceback в журнал попадают только имена функций и номера строк. Админка и эксплуатационные пробы используют собственные форматы.

### Применение к следующим сценариям

Предлагаемые значения вводятся вместе с соответствующей функцией и контрактными тестами. Имена в таблице используют тот же префикс URN.

| HTTP | Суффикс type | Разрешённые расширения и заголовки | Уровень |
| --- | --- | --- | --- |
| 403 | insufficient-role | `required_role` | WARNING |
| 403 | rubric-access-denied | `rubric_id`, `action` | WARNING |
| 403 | article-action-forbidden | `action`, `current_status` | WARNING |
| 409 | invalid-transition | `current_status`, `action`, доступные субъекту `allowed_transitions` | WARNING |
| 422 | comment-required | `errors` с путём `["body", "comment"]` | INFO |
| 422 | publish-requirements-not-met | `missing_fields` | INFO |
| 409 | slug-already-exists | `slug` в пределах видимости пользователя | WARNING |
| 422 | unsafe-markdown | Код причины `reason`, в логе `security_event=true` | WARNING |
| 422 | unknown-directive | `directives` после проверки имён | INFO |
| 422 | broken-media-reference | Доступные субъекту `missing_media_ids` | WARNING |
| 409 | media-not-ready | `media_id`, `media_status` | INFO |
| 409 | media-in-use | `media_id`, `referencing_articles_count` | INFO |
| 428 | precondition-required | Требуется If-Match | WARNING |
| 400 | invalid-etag | Ошибка формата If-Match | WARNING |
| 412 | etag-mismatch | `current_etag` и ETag, например `"5"` | WARNING |
| 400 | invalid-idempotency-key | Ключ отсутствует или имеет неверный формат | WARNING |
| 422 | idempotency-payload-mismatch | С тем же ключом получено другое тело | WARNING |
| 409 | idempotency-in-progress | Retry-After в секундах | INFO |
| 413 | media-too-large | `max_bytes`, `actual_bytes` | INFO |
| 415 | unsupported-media-type | `detected_mime`, `allowed_mimes` | INFO |
| 422 | corrupted-media | Безопасный код причины `reason` | WARNING |
| 503 | storage-unavailable | Retry-After в секундах | ERROR |
| 429 | rate-limit-exceeded | Retry-After в секундах | WARNING |

На публичном маршруте скрытая статья даёт тот же 404, что и отсутствующая. Сравнение версий принадлежит домену, а HTTP-слой переводит актуальную версию в ETag. Значение Idempotency-Key остаётся закрытым.

Для входа и отзыва доступа действует решение о Django database-backed sessions и CSRF. Предложенные в исходном материале JWT, refresh-токены и Bearer challenge потребовали бы пересмотра принятого решения владельцем. [ADR 0009](0009-authentication.md)

## Альтернативы

Формат DMR `detail[]` потребовал бы отдельного обработчика для ошибок Django. Переговоры о двух форматах усложнили бы типизацию клиента и поддержку повторов.

## Последствия и переход клиентов

Переход донорского API выполняется сразу. Клиент различает ошибки по `type`, отображает `detail` как строку и читает ошибки формы из `errors`. Для обращения в поддержку копирует `request_id`. Повтор операции получает собственный ID попытки. OpenAPI описывает контент ошибок отдельно от успешных ответов.
