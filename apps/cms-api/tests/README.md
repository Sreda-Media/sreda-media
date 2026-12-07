# Тесты `cms-api`

Инструменты (`pytest`, `pytest-django`, `pytest-cov`, `pytest-xdist`,
`polyfactory`, `schemathesis`, `django-test-migrations`) уже объявлены в
dev-группе `pyproject.toml`. Тесты конфигурации и логирования запускает `just tests`.
Этот рецепт входит в `just check`.

Конвенции тестов CMS

- pytest-стиль вместо `django.test.TestCase`;
- `dmr_rf` (`DMRRequestFactory`) — unit-тесты контроллеров без роутинга,
  `dmr_client` (`DMRClient`) — полный цикл; для async — `DMRAsync*`;
- `polyfactory` генерирует payload из DTO (`__check_model__ = True`);
- `schemathesis` — property-based проверки против OpenAPI-схемы;
- приоритет по ADR 0004 §2 и ADR 0012: переходы статусов, object-level права,
  rollback без уведомления. Процент покрытия не самоцель.

## Auth: где что проверяется

| Файл | Что доказывает |
| --- | --- |
| `test_auth_oidc.py` | Реальный `TelegramOidcAdapter` поверх `httpx.MockTransport`: подпись RS256 по JWKS, iss/aud/exp/iat/nonce, обязательные `sub`/`id`, отказ провайдера. Mock провайдер написан нами — он кодирует наши предположения о контракте Telegram, **не** подтверждает его (AC-6/Q9). |
| `test_auth_flow.py` | Сквозной контракт start → callback → me → logout через `FakeOidcPort`; плюс `mock_oidc_provider` прогоняет весь flow через **реальный адаптер** + mock-провайдер. |
| `test_auth_concurrency.py` | Настоящая гонка: два потока, две независимые транзакции PostgreSQL, один invite; ASGI-стек через `AsyncClient` (сессионная попытка однократна, logout, деактивация → 403). Выполняется всегда. |
| `test_auth_containers.py` | Те же сценарии на PostgreSQL из Docker (`testcontainers`). **Скипается без демона Docker** — это не замена `test_auth_concurrency.py`, а воспроизводимый CI-дубль. В CI с Docker оба набора обязаны быть зелёными. |
| `test_auth_policy.py` | RBAC + объектные проверки по связям (AC-7) на фиктивном контракте `MaterialRelation`; интеграция с реальным `Content` — отдельный PR (#25/#30). |
| `test_auth_throttling.py` | Контракт `429` с `Retry-After` и `503` с типом ошибки Valkey. |
| `test_auth_valkey.py` | Два процесса Daphne делят Valkey и PostgreSQL. Проверяются параллельные запросы, TTL, вход через разные реплики, перезапуск, сбой и восстановление Valkey. В CI отсутствие Docker считается ошибкой. |

Запуск только контейнерных тестов при наличии Docker:
`uv run pytest tests/test_auth_containers.py tests/test_auth_valkey.py -q -rs`.
