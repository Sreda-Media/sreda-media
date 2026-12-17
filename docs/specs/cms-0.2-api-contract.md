# CMS 0.2 — API-контракт, трассировка и согласования

**Версия:** 0.2 · **Статус:** design-first контракт на согласовании · **Владелец:** Илья (`@Cewerty`)

**Основание:** [Поведение CMS 0.2](cms-0.2-content-plan.md), PRD CONTENT-02/03, AUTH-01–04, PLAN-01–08, PLAN-10, NOTIF-01–03, ADR 0004, 0009–0014, 0018–0019. Целевой OpenAPI: `apps/cms-api/openapi.json`.

## 1. Статус контракта и реализации

`apps/cms-api/openapi.json` — воспроизводимый **target contract**, собранный из текущей runtime DMR schema и contract-only DMR Router. Router контента не монтируется в production `urlpatterns`; наличие операции в target не означает её реализацию. `/docs/openapi.json/` показывает только фактически смонтированный runtime API.

Все защищённые операции используют Django database-backed session и CSRF для изменений по ADR 0009. Публичная витрина 0.1 этот API не вызывает. Публикационный snapshot API 0.4 здесь не описывается.

## 2. Операции

| Приоритет | Операция | Назначение и права |
| --- | --- | --- |
| Must | `GET /api/v1/contents/` | Видимый actor реестр с фильтрами и пагинацией |
| Must | `POST /api/v1/contents/` | Author/trusted_author/editor; `Idempotency-Key`; автор самоназначается при пустом responsible |
| Must | `GET /api/v1/contents/{content_id}/` | Detail, `deadline_changes`, `allowed_transitions`, ETag |
| Must | `PATCH /api/v1/contents/{content_id}/` | Рабочие поля по object/action policy; `If-Revision` |
| Must | `PUT /api/v1/contents/{content_id}/deadline/` | Responsible/editor; первичное назначение или перенос с записью аудита; `If-Revision` |
| Must | `POST /api/v1/contents/{content_id}/transitions/` | FSM action по роли; `If-Revision` + `Idempotency-Key` |
| Should | `GET /api/v1/contents/dashboard/` | `upcoming`, `overdue`, `recently_published`; read projection |
| Should | `GET /api/v1/contents/{content_id}/status-history/` | Append-only история who/when/from/to с пагинацией |
| Must | `GET /api/v1/rubrics/` | Справочник для форм и фильтров; archived по умолчанию скрыты |
| Must | `GET /api/v1/staff/` | Сотрудники для назначения или фильтра по ответственному (§3.1) |
| Must | `GET /api/v1/guest-authors/` | Справочник подписей для author, trusted_author, editor, observer |
| Must | `GET /api/v1/guest-authors/{guest_id}/` | Те же права чтения, ответ `200 GuestAuthor` с ETag |
| Must | `POST /api/v1/guest-authors/` | Только editor |
| Must | `PATCH /api/v1/guest-authors/{guest_id}/` | Только editor; `If-Match` |

`DELETE` карточек, справочников и истории нет. CRUD рубрик, HTTP-отправка уведомлений, retry delivery и weekly digest endpoint не создаются. Для `GET /rubrics/` параметр `include_inactive=true` доступен только editor; остальные роли получают `403 permission-denied`, а не молча отфильтрованный ответ.

## 3. Реестр и read models

Query `GET /contents/`:

| Параметр | Обязательность и правила |
| --- | --- |
| `page` | Optional integer ≥ 1, default 1 |
| `page_size` | Optional integer 1–100, default 50 |
| `kind`, `status` | Optional; повторяемые параметры, значения внутри одного фильтра — OR, разные фильтры — AND |
| `responsible_id`, `rubric_id` | Optional UUID |
| `overdue` | Optional boolean; только `true` ограничивает выборку просроченными |
| `search` | Optional string; поиск по title и slug |

Ответ: `items`, `page`, `page_size`, `total`, `total_pages`. Пустая выборка и страница за диапазоном — 200 с `items=[]`. Сортировка: `planned_date ASC NULLS LAST`, затем `id ASC`. `total` вычисляется после object-level видимости. Клиентского `as_of` нет.

`ContentSummary` содержит `id`, `slug`, `title`, `kind`, `status`, `rubric`, `responsible`, `coauthors`, `guest_authors`, `planned_date`, `publication_url`, `is_overdue`, `revision`, `published_at`. `ContentDetail` добавляет `deadline_changes`, `allowed_transitions`, `created_at`, `updated_at`.

`rubric`, `responsible`, `planned_date`, `publication_url`, `published_at` nullable по состоянию. Массивы авторов всегда non-null, возможно пустые. Идентификаторы внешнего API — UUID, внутренние Django PK и Telegram/provider IDs не раскрываются.

В каждом `ContentDetail` массив `deadline_changes` содержит всю историю с первого назначения, в том числе из POST. Порядок — `changed_at ASC`, при совпадении — внутренняя ревизия срока ASC. Пустая история возвращается как `[]`. Пагинации и скрытого ограничения длины в 0.2 нет.

### 3.1. Сотрудники для назначения и фильтра

`GET /api/v1/staff/` требует параметр `purpose`. Пропуск или другое значение даёт `422 validation-failed`. Требуется действующая сессия активного сотрудника. Запрещённый режим даёт `403 permission-denied`.

| purpose | Кто читает | Кого возвращает |
| --- | --- | --- |
| `assignment` | author, trusted_author, editor | Всех активных author, trusted_author и editor для responsible и coauthors |
| `filter` | Те же роли и observer | Уникальных по UUID ответственных из всех видимых вызывающему карточек, включая бывших сотрудников на опубликованных материалах |

Фильтры и страница реестра на выдачу не влияют. Для `admin` закрыты оба режима. Ответ `200 StaffList` содержит только `items: Actor[]`. Поиск по имени выполняет клиент. Сервер возвращает весь список по `display_name ASC` (ru-RU без учёта регистра), затем по `id ASC`. Пустой ответ — `{"items":[]}`.

`Actor.id` совпадает с `MeSchema.uid` того же сотрудника. Этот UUID передают в `responsible_id` и `coauthor_ids`. При записи сервер повторно проверяет допустимость назначения. Если после явной передачи в POST или PATCH автор теряет видимость, успешный ответ содержит `allowed_transitions=[]`. Клиент возвращает автора к реестру. Следующий GET карточки вернёт 404.

## 4. Записи: обязательность и nullable

### 4.1. `POST /contents/`

| Поле | Request | Семантика |
| --- | --- | --- |
| `title` | Required non-null string, trimmed, 1–200 | Рабочее название |
| `kind` | Required enum | `article`, `video`, `podcast`, `post` |
| `slug` | Optional nullable string | Существующий slug или автогенерация |
| `rubric_id` | Optional nullable UUID | Обязателен только при `start_work` |
| `responsible_id` | Optional nullable UUID | Для автора null/omission → создатель; для редактора остаётся null |
| `coauthor_ids` | Optional non-null UUID[], default `[]`, unique | Только кандидаты из `assignment` |
| `guest_author_ids` | Optional non-null UUID[], default `[]`, unique | Только GuestAuthor |
| `planned_date` | Optional nullable `date` | Обязателен при `submit_for_review` |
| `publication_url` | Optional nullable string, max 2048 | HTTPS + provider rules; не меняет статус |

Ответ `201 ContentDetail` содержит первичный `ETag` и `revision=1`. Неизвестные поля дают 422.

При пропуске `planned_date` или `null` история пуста, ревизии срока и напоминаний нет. С датой та же транзакция создаёт первую запись `DeadlineChangeAuditLog`, ревизию срока 1 и планирует NOTIF-01. В ответе уже видна запись с `previous_date=null`, `new_date=planned_date`, `reason=null`, `changed_by` равным создателю и `changed_at=created_at`.

Сегодняшняя и прошлая даты допустимы. По рабочему правилу PLAN-03 (Q-03) новая идея с таким сроком сразу получает `is_overdue=true` и первый эпизод просрочки. Порядок доставки описан в разделе «Уведомления» [спецификации плана](cms-0.2-content-plan.md).

### 4.2. `PATCH /contents/{content_id}/`

Все поля optional, но требуется минимум одно: `title`, `kind`, `rubric_id`, `responsible_id`, `coauthor_ids`, `guest_author_ids`, `publication_url`. `title` и `kind` non-null; коллекции non-null при передаче. `rubric_id` и `responsible_id` nullable только там, где состояние допускает отсутствие. `kind` меняется только в `idea` отдельным use case. `publication_url=null` запрещён для нестатейного `published`.

`status`, `planned_date`, `slug`, `id`, `revision`, `is_overdue`, `published_at`, история и служебные timestamps запрещены. `If-Revision` обязателен. Response `200 ContentDetail` с новым ETag.

### 4.3. `PUT /contents/{content_id}/deadline/`

```json
{
  "planned_date": "2026-11-30",
  "change_reason": "Съёмку перенесли на выходные"
}
```

- `planned_date`: required non-null `date`; null всегда отклоняется транспортной схемой.
- `change_reason`: optional nullable string, максимум 1000 символов; required non-blank при замене существующей даты, при первичном назначении должен быть null/omitted.
- Обязателен `If-Revision`. После проверки прав, статуса и ревизии та же дата возвращает `200 ContentDetail` без изменения карточки, аудита, ревизий и напоминаний. Устаревшая ревизия даёт 412 даже при совпадении дат.
- При изменении даты создаются запись аудита и новая ревизия срока. Причина обязательна и для замены даты, заданной через POST. Ответ — `200 ContentDetail`.

### 4.4. `POST /contents/{content_id}/transitions/`

```json
{"action": "publish"}
```

`action`: required enum `start_work`, `submit_for_review`, `request_changes`, `approve`, `schedule`, `publish`, `cancel`. Общего поля status нет. Response `200 ContentDetail`.

### 4.5. Гостевые авторы

Create: `display_name` required non-blank, `signature` и `url` optional nullable. Response `201`. PATCH принимает минимум одно из этих полей и `If-Match`. Удаления нет. UUID гостя нельзя использовать как responsible/coauthor.

## 5. Concurrency и идемпотентность

Все успешные GET контент-плана требуют `Cache-Control: private, no-store`. Сильный `ETag` непрозрачен и относится к представлению ресурса. Клиент не вычисляет его из `revision`. После смены даты по Екатеринбургу актуальную просрочку получают повторным GET.

### 5.1. Материалы

Перед действием из реестра или дашборда клиент запрашивает `GET /contents/{content_id}/` и использует `allowed_transitions` и `revision` из этого ответа. Для PATCH карточки, PUT срока и POST перехода обязателен `If-Revision` с целым числом от 1. Сервер атомарно сверяет сохранённую ревизию при записи. Изменение представления из-за времени или прав меняет сильный ETag detail. Само по себе оно не повышает ревизию. Права проверяются при каждой операции.

При `412 revision-mismatch` клиент получает `current_revision` и перечитывает карточку перед повторным действием.

### 5.2. Гостевые авторы

При открытии формы редактор загружает `GET /guest-authors/{guest_id}/` и передаёт полученный `ETag` целиком с кавычками в `If-Match` для PATCH. При `412 etag-mismatch` сервер возвращает текущий тег в заголовке `ETag` и поле `current_etag`. Клиент сохраняет черновик, автоматически запрашивает detail, показывает изменения и после подтверждения редактора повторяет PATCH с тегом из последнего GET.

Например, у строки списка `revision=7`. Форма получает `ETag: "guest-b3c1"` из GET и отправляет `If-Match: "guest-b3c1"`. Если сервер отвечает 412, до следующего GET запись может измениться ещё раз. Поэтому для подтверждённого повтора нужен именно тег ответа, поля которого редактор сравнил с черновиком.

### 5.3. Идемпотентность

- Для POST создания материала и POST перехода обязателен UUID `Idempotency-Key`. Для того же вызывающего, метода, пути, ключа, тела и исходного `If-Revision` у перехода точный повтор возвращает сохранённые статус, тело и ETag. Для создания это исходный 201, для перехода — 200. Ревизии, аудит, эпизоды и outbox не дублируются.
- Сервер проверяет действующий доступ, затем ищет сохранённый результат до сверки текущей ревизии. Если к моменту повтора изменилась просрочка, актуальное состояние запрашивают через GET.
- Другое тело или другой исходный If-Revision с тем же ключом — `422 idempotency-payload-mismatch`; выполняющийся запрос — `409 idempotency-in-progress` + `Retry-After`; отсутствующий/неверный ключ — `400 invalid-idempotency-key`.
- Retention ключа — 24 часа по умолчанию, настраивается. Ошибки входной валидации до use case ключ не расходуют.

## 6. Ошибки

Все ошибки `/api/v1/` — `application/problem+json` по ADR 0019 с `type`, `title`, `detail`, `status`, `request_id`, `instance=urn:uuid:<request_id>` и `X-Request-Id`.

| HTTP | `type` suffix | Когда и расширения |
| --- | --- | --- |
| 400 | `malformed-request` | Повреждённый JSON/query |
| 400 | `invalid-etag`, `invalid-revision`, `invalid-idempotency-key` | Неверный формат заголовка |
| 401 | `unauthorized` | Нет действующей сессии |
| 403 | `permission-denied`, `csrf-failed` | Нет action/object права или CSRF |
| 404 | `not-found` | Ресурс отсутствует или скрыт object policy |
| 405 | `method-not-allowed` | Метод не поддерживается; `Allow` |
| 406 | `not-acceptable` | Нет доступного успешного формата |
| 409 | `invalid-transition` | `current_status`, `action`, `allowed_transitions` |
| 409 | `slug-already-exists` | Явно переданный занятый slug |
| 409 | `idempotency-in-progress` | Повтор выполняется; `Retry-After` |
| 412 | `revision-mismatch` | Материал, `current_revision` |
| 412 | `etag-mismatch` | `current_etag` и новый `ETag` |
| 422 | `validation-failed` | `errors[{loc,msg,code}]`, minItems=1 |
| 422 | `publish-requirements-not-met` | `missing_fields` |
| 422 | `idempotency-payload-mismatch` | Ключ уже связан с другим payload |
| 428 | `precondition-required` | Отсутствует обязательный `If-Revision` материала или `If-Match` гостя |
| 500 | `internal-error` | Без ORM/SDK/PostgreSQL internals |

## 7. Примеры

### 7.1. Создание идеи редактором без responsible и срока

Request:

```http
POST /api/v1/contents/
Idempotency-Key: 7d0f1ee3-bca2-4f83-a906-d9f50ad28b79
Content-Type: application/json
```

```json
{
  "title": "Как работали перфокарты",
  "kind": "video",
  "rubric_id": null,
  "responsible_id": null,
  "coauthor_ids": [],
  "guest_author_ids": [],
  "planned_date": null,
  "publication_url": null
}
```

Response `201`, ключевые поля:

```json
{
  "id": "eb76e4c2-c8d4-4c1f-9d3f-e255931a68e2",
  "slug": "kak-rabotali-perfokarty",
  "title": "Как работали перфокарты",
  "kind": "video",
  "status": "idea",
  "rubric": null,
  "responsible": null,
  "coauthors": [],
  "guest_authors": [],
  "planned_date": null,
  "publication_url": null,
  "is_overdue": false,
  "revision": 1,
  "published_at": null,
  "allowed_transitions": ["cancel"],
  "deadline_changes": []
}
```

`ETag: "card-682bd2"`.

### 7.2. Ссылка не публикует карточку

Request:

```http
PATCH /api/v1/contents/eb76e4c2-c8d4-4c1f-9d3f-e255931a68e2/
If-Revision: 7
```

```json
{"publication_url": "https://www.youtube.com/watch?v=abcdefghijk"}
```

Response `200`: `status="in_progress"`, `publication_url` сохранён, `revision=8`. Отдельный `POST transitions/` с `{"action":"publish"}` доступен только editor и только из `approved` или `scheduled`.

### 7.3. Перенос срока без причины отклонён

Response `422 application/problem+json`:

```json
{
  "type": "urn:cms:error:validation-failed",
  "title": "Ошибка валидации",
  "detail": "Проверьте указанные поля.",
  "status": 422,
  "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "errors": [
    {"loc": ["body", "change_reason"], "msg": "Укажите причину переноса срока.", "code": "required"}
  ]
}
```

Старая дата, статус и история не меняются.

### 7.4. Публикация без ссылки отклонена

```json
{
  "type": "urn:cms:error:publish-requirements-not-met",
  "title": "Материал не готов к публикации",
  "detail": "Добавьте ссылку на опубликованный материал.",
  "status": 422,
  "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "missing_fields": ["publication_url"]
}
```

### 7.5. Недопустимый переход

```json
{
  "type": "urn:cms:error:invalid-transition",
  "title": "Недопустимый переход",
  "detail": "Действие недоступно в текущем статусе.",
  "status": 409,
  "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "current_status": "idea",
  "action": "publish",
  "allowed_transitions": ["start_work", "cancel"]
}
```

### 7.6. Устаревшая ревизия

При записи материала с `If-Revision: 7` сервер отвечает `412`.

```json
{
  "type": "urn:cms:error:revision-mismatch",
  "title": "Карточка изменилась",
  "detail": "Прочитайте актуальную версию и повторите изменение.",
  "status": 412,
  "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
  "current_revision": 8
}
```

### 7.7. Первичный срок в POST

Редактор создаёт идею 26 ноября с телом `{"title":"Как работали перфокарты","kind":"video","planned_date":"2026-11-30"}` и новым ключом. Фрагмент ответа `201` показывает результат назначения.

```json
{
  "planned_date": "2026-11-30",
  "created_at": "2026-11-26T04:00:00Z",
  "deadline_changes": [{
    "previous_date": null,
    "new_date": "2026-11-30",
    "reason": null,
    "changed_by": {"id": "c0b94c38-1493-4284-9602-7aa4a48803b2", "display_name": "Анна"},
    "changed_at": "2026-11-26T04:00:00Z"
  }]
}
```

## 8. Трассировка требований

| ID требования | Критерий | Операция API или фоновый сценарий | Способ проверки |
| --- | --- | --- | --- |
| CONTENT-02 | AC-02, AC-15 | `GET /rubrics/`; create/PATCH contents | Рубрика обязательна по переходу; архивные не назначаются |
| CONTENT-03 | AC-03, AC-15 | `GET/POST/PATCH /guest-authors*`; contents coauthors/guests | Подпись статьи; гость без доступа |
| AUTH-01–03 | Auth AC-1/3–6 | Существующие `/api/v1/auth/*`; content session policy | Существующие OIDC/CSRF/identity-тесты; реальный Telegram отдельно |
| AUTH-04 | AC-14 | AccountAdminService + content application service | Деактивация/смена роли атомарно меняет назначения и доступ |
| PLAN-01 | AC-01, AC-17, AC-22, AC-23 | `POST /contents/`; create DTO | Optional/nullable и самоназначение |
| PLAN-02 | AC-02–06 | `POST /contents/{id}/transitions/` | Матрица FSM, запрещённые переходы и права |
| PLAN-03 | AC-07–09, AC-21, AC-23 | `PUT deadline/`, `is_overdue` в list/detail | Все дни недели, полночь, продление и сдача на проверку |
| PLAN-04 | AC-10, AC-22 | `GET /contents/`, `GET /staff/` | Фильтры, пагинация, total и видимость |
| PLAN-05, Should | AC-19 | `GET /contents/dashboard/` | Границы 7 дней и read projection |
| PLAN-06 | AC-05, AC-06, AC-18 | `PATCH contents`; `publish` transition | Ссылка не меняет статус; publish только editor |
| PLAN-07 | AC-04, AC-10, AC-11, AC-14, AC-16, AC-22, AC-25 | Все content operations | Object visibility/action tests для каждой роли |
| PLAN-08, Should | AC-20 | `GET /contents/{id}/status-history/` | Who/when/from/to и append-only |
| PLAN-10, Must | AC-09, AC-23, AC-24 | `deadline_changes` в `GET /contents/{id}/` | Старая/новая дата, причина, actor, время |
| NOTIF-01 | AC-12, AC-13, AC-23, AC-24 | EditorialNotificationFacade → scheduler/outbox → worker → NotificationPort | Frozen clock, recipients, эпизоды, retry/unknown; HTTP не требуется |
| NOTIF-02 | AC-03, AC-12 | `submit_for_review` → outbox | Оба редактора, rollback без отправки |
| NOTIF-03, Could | Отдельная работа при взятии Could | Фоновая отключаемая weekly digest | Opt-out и dedup; HTTP-операцию не создавать |

## 9. Состояние согласований PRD и ADR на 15.12.2026

| Документ | Изменение | Статус или владелец |
| --- | --- | --- |
| PRD PLAN-06 | Ссылка сохраняет статус. Выпуск подтверждает редактор после проверки. | Подтверждено Кариной, внесено в PRD |
| PRD PLAN-03 | Общий календарь Екатеринбурга для всех дней. Граница сдачи автором при продлении — переход в `in_review`. | Рабочая трактовка владельца, см. Q-03 |
| PRD NOTIF-01 | За день до срока и при просрочке в 09:00 ответственному и редакторам. Одно сообщение на эпизод просрочки. | Подтверждено Кариной, внесено в PRD |
| PRD PLAN-10 | Перенос с причиной, прежней и новой датами в истории. | Карина подтвердила, В. В. ранее запросил историю. Внесено в PRD. |
| PRD PLAN-01/07 | Самоназначение автора, ответственный и рубрика при старте, срок при передаче на проверку. Перенос вынесен в PLAN-10. | Карина подтвердила перенос, остальные детали сверить при показе |
| PRD PLAN-07 · Q-04 | `observer` читает план, просрочки, карточки и историю. Создание, редактирование и смена статуса возвращают `403` без побочных эффектов (AC-11). | В. В. Панасеня подтвердил права для 0.2. Изменений OpenAPI не требуется. |
| Roadmap | Не включать создание идей наблюдателем или placements в 0.3 без отдельного решения | Илья, Карина, Панасеня |
| ADR 0004 §2 | Общая проверка и отдельное решение редактора о выпуске. | Внесено |
| ADR 0010 | Валидная ссылка обязательна для выпуска видео, подкаста и поста. Сохранение URL не публикует карточку. | Внесено |
| ADR 0012 §2 | Идентификатор эпизода в ключе уведомления о просрочке. | Внесено. Выбор реализации фасада остаётся за Ильёй. |
| ADR 0013 | TaskIQ + RabbitMQ + Tenacity/DLQ — кандидат после spike; статус Proposed не менять автоматически | Илья + Костя |
| Новый/обновлённый ADR FSM | `python-statemachine` V3 в domain/application границе после compatibility check | Илья |
| ADR 0009 + Auth spec | Деактивация/потеря рабочей роли снимает активные назначения; published подпись сохраняется | Илья; сверка с Кариной |
| ADR 0014 §3 | Design-first contract-only DMR Router и target/runtime схемы; production к реализации совпадает с target | Илья — согласовано в Q26 |
| ADR 0019 / Auth | Отдельно разрешить `rate-limit-exceeded` против реализованного `too-many-requests`; не менять молча в #23 | Илья |

## 10. Вопросы frontend перед приёмкой #23

Адресаты по актуальному CONTRIBUTING: Сергей (`@Suropchek`) и Лиза (`@Pukcha24`).

1. Достаточно ли `ContentSummary` для реестра или нужны дополнительные колонки без увеличения payload?
2. Подтвердить `page/page_size`, фиксированную сортировку, пустую страницу 200 и формат повторяемых `kind/status` в используемом mock/TS-клиенте.
3. Проверить в моках `Idempotency-Key`, replay, `If-Revision` для материала и `If-Match` для гостя.
4. Проверить сохранение черновика гостя, автоматический GET и подтверждение после 412.
5. Достаточно ли `allowed_transitions` и `errors[].loc` для кнопок и серверных ошибок формы?
6. Подходит ли разделение `deadline_changes` в detail и отдельной Should `status-history/`?
7. Нужны ли `include_inactive` для rubrics и как показывать архивную рубрику на старой карточке?
8. Удобны ли для форм самоназначение автора, раздельные staff/guest authors и запрет редактирования опубликованных полей?
9. Подтвердить `limit=10` и полезность трёх секций dashboard для макетов.
10. Согласовать 404 для невидимой карточки и 403 для видимой, но запрещённой операции.
11. Зафиксировать, что target OpenAPI можно использовать для mock, но живые Content operations пока не доступны.

Отдельные существующие замечания baseline не маскируются расширением: недостижимый `200` Telegram callback, чрезмерно широкие COMMON_PROBLEMS и устаревшие README/AGENTS требуют отдельных точечных исправлений или явного включения в PR.

### Локальная проверка ответов через Prism

Из корня репозитория запустите Prism с целевой схемой.

```bash
npx --yes @stoplight/prism-cli@5.15.11 mock apps/cms-api/openapi.json
```

Для реестра доступны именованные примеры `populated` и `empty` с HTTP 200 и
`permissionDenied` с HTTP 403. В `populated` есть карточка без срока. Для
`GET /api/v1/auth/me/` доступны `author`, `editor`, `observer` и `admin`.

```bash
curl -i -b 'sessionid=mock-session' -H 'Prefer: code=200, example=empty' \
  http://127.0.0.1:4010/api/v1/contents/
curl -i -b 'sessionid=mock-session' -H 'Prefer: code=403, example=permissionDenied' \
  http://127.0.0.1:4010/api/v1/contents/
```

В этих запросах cookie служит для проверки формы запроса. Для выбора роли и
проверки отображения прав выберите соответствующий пример `me` и ответ
реестра явно. Правила авторизации и фильтрации проверяются отдельно на CMS API.

## 11. Выполненные проверки

Проверено 11.12.2026:

| Проверка | Результат |
| --- | --- |
| `just contract-baseline` | Успешно: target экспортирован через `dmr_export_schema config.contract_schema:schema` |
| `just contract` | Успешно: повторный экспорт совпадает с `apps/cms-api/openapi.json` |
| `uv run pytest -q tests/test_content_contract.py` | **8 passed**, 2 warnings (Daphne deprecation) |
| Schemathesis `from_dict` в `test_export_is_reproducible_and_valid_openapi` | Target загружен; повторный export идентичен. Live property-тесты не запускались |
| `just lint` | Успешно |
| `just types` | Успешно: 0 errors |
| `just django` | Успешно: Django check и no changes; warning о недоступной БД при проверке migration history |
| `just deploy-strict` | Успешно |
| `uv run python scripts/check.py` | Успешно: документы, ADR, Markdown, CODEOWNERS и шаблоны секретов |
| `uv run mkdocs build --strict` | Не выполнено: executable `mkdocs` отсутствует в окружении; зависимости не устанавливались |
| Полный `just check` | Статические стадии прошли; pytest: **142 passed, 4 skipped, 37 errors**. Ошибки — недоступный PostgreSQL `127.0.0.1:55432`; Docker в окружении не найден. Общий gate не зелёный |

Contract-тесты подтверждают, что content paths отсутствуют в runtime и не разрешаются через Django URL resolver, target/runtime paths не пересекаются, экспорт воспроизводим, DTO отклоняет unknown/null/empty PATCH, обязательные headers/ETag/error unions/examples и Should-приоритеты присутствуют.

Не проверено и не реализовано: живые Content-операции, PostgreSQL FSM/outbox, конкурентные Content use cases, Telegram delivery, python-statemachine и production Dishka providers. Существующие замечания auth baseline (callback 200, широкие COMMON_PROBLEMS, naming rate-limit) этим изменением не исправлялись.
