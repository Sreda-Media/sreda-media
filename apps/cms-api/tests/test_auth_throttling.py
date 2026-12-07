"""HTTP-контракт throttling /auth/ (ADR 0017 § 3)."""

import pytest
from django.test import Client
from dmr.throttling import AsyncThrottle
from redis.exceptions import ConnectionError as ValkeyConnectionError

from apps.users.models import CustomUser
from config.runtime import get_settings

START = "/api/v1/auth/telegram/start/"


@pytest.mark.django_db
def test_valkey_failure_returns_service_unavailable(monkeypatch, fake_oidc):
    async def unavailable(*_args):
        raise ValkeyConnectionError

    monkeypatch.setattr(AsyncThrottle, "__call__", unavailable)
    response = Client().post(START, {}, content_type="application/json")
    assert response.status_code == 503
    assert response.json()["type"] == "urn:cms:error:throttle-unavailable"
    assert response.json()["request_id"] == response["X-Request-Id"]


@pytest.mark.django_db
def test_start_is_throttled_and_returns_problem(fake_oidc):
    """11-я попытка с одного IP в минуту → 429, а не 200."""
    settings = get_settings()
    client = Client()
    # Лимит задан в START_THROTTLE; берём из модуля, чтобы тест не расходился с кодом.
    from apps.accounts.throttling import START_THROTTLE  # noqa: PLC0415

    limit = START_THROTTLE.max_requests
    statuses = [client.post(START, {}, content_type="application/json").status_code for _ in range(limit)]
    assert statuses == [200] * limit
    throttled = client.post(START, {}, content_type="application/json")
    assert throttled.status_code == 429
    assert throttled["Content-Type"] == "application/problem+json"
    body = throttled.json()
    assert body["type"] == "urn:cms:error:too-many-requests"
    assert body["status"] == 429
    assert body["request_id"] == throttled["X-Request-Id"]
    assert "Retry-After" in throttled
    assert settings.cache_backend.endswith("LocMemCache")


@pytest.mark.django_db
def test_throttle_runs_before_auth(fake_oidc):
    """Анонимный перебор start ограничивается до auth, а не после неё."""
    from apps.accounts.throttling import START_THROTTLE  # noqa: PLC0415

    client = Client()
    for _ in range(START_THROTTLE.max_requests):
        assert client.post(START, {}, content_type="application/json").status_code == 200
    # Даже с валидной сессией admin лимит уже исчерпан.
    admin = CustomUser.objects.create_user(username="throttle-admin", password=None, role=CustomUser.Role.ADMIN)
    client.force_login(admin)
    assert client.post(START, {}, content_type="application/json").status_code == 429
