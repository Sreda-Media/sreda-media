"""Фикстуры подмены внешнего OIDC-порта (ADR 0011 § 6)."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
import structlog
from dishka import Provider, Scope, make_async_container, provide
from django.conf import settings
from structlog.stdlib import BoundLogger

from apps.accounts.di import AccountsProvider
from apps.accounts.ports import TelegramOidcPort, VerifiedIdentity
from apps.core.health.di import HealthProvider
from apps.core.ioc import AppProvider
from config.runtime import AppSettings, get_settings
from tests.mock_oidc_provider import StatefulMockOidcProvider


class FakeOidcPort:
    """Локальная OIDC-фикстура: проверенная identity без сетевых вызовов."""

    def __init__(
        self,
        *,
        subject: str = "telegram-sub-1",
        telegram_id: int = 123456789,
        name: str = "Аня",
        preferred_username: str = "anya",
        issuer: str = "https://oauth.telegram.org",
    ) -> None:
        self.identity = VerifiedIdentity(
            subject=subject,
            issuer=issuer,
            telegram_id=telegram_id,
            name=name,
            preferred_username=preferred_username,
        )
        self.error: Exception | None = None
        self.calls: list[dict[str, str]] = []

    async def build_authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        """Вернуть детерминированный URL с параметрами попытки."""
        return (
            "https://oauth.telegram.org/authorize?"
            f"state={state}&nonce={nonce}&code_challenge={code_challenge}&code_challenge_method=S256"
        )

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> VerifiedIdentity:
        """Вернуть проверенную identity или заранее заданную ошибку."""
        self.calls.append({"code": code, "code_verifier": code_verifier, "nonce": nonce})
        if self.error is not None:
            raise self.error
        return self.identity


class FixedClock:
    """Часы с фиксированным моментом для детерминированных сроков."""

    def __init__(self, moment: datetime | None = None) -> None:
        self._moment = moment or datetime(2026, 12, 4, tzinfo=UTC)

    def now(self) -> datetime:
        return self._moment

    def timestamp(self) -> int:
        return int(self._moment.timestamp())


def _build_container(port: TelegramOidcPort):
    """Собрать контейнер с подменённым OIDC-портом (используется обоими фикстурами)."""

    class FakeProvider(Provider):
        @provide(scope=Scope.APP, override=True)
        def provide_oidc_port(self) -> TelegramOidcPort:
            return port

    return make_async_container(
        AppProvider(),
        HealthProvider(),
        AccountsProvider(),
        FakeProvider(),
        context={
            AppSettings: get_settings(),
            BoundLogger: structlog.stdlib.get_logger("cms.test"),
        },
    )


@pytest.fixture(autouse=True)
def _clear_throttle_cache() -> None:
    """LocMemCache живёт между тестами в одном процессе — сбрасываем счётчики."""
    from django.core.cache import caches  # noqa: PLC0415

    caches["default"].clear()


@pytest.fixture
def fake_oidc(monkeypatch) -> Iterator[FakeOidcPort]:
    """Подменить APP-scope OIDC-порт fake-реализацией на время теста."""
    port = FakeOidcPort()
    container = _build_container(port)
    monkeypatch.setattr(settings, "__DISHKA_CONTAINER__", container, raising=False)
    try:
        yield port
    finally:
        asyncio.run(container.close())


@pytest.fixture
def mock_oidc_provider(monkeypatch) -> Iterator[StatefulMockOidcProvider]:
    """Прогнать РЕАЛЬНЫЙ адаптер через mock OIDC-провайдер (не подмену порта)."""
    provider = StatefulMockOidcProvider()
    adapter = provider.build_adapter()
    container = _build_container(adapter)
    monkeypatch.setattr(settings, "__DISHKA_CONTAINER__", container, raising=False)
    try:
        yield provider
    finally:
        asyncio.run(container.close())
        asyncio.run(adapter.aclose())
