"""Throttling auth-эндпоинтов (ADR 0017 § 3, спека § 6.1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from dmr.throttling import AsyncThrottle, Rate
from dmr.throttling.backends.redis import AsyncRedis
from dmr.throttling.cache_keys import BaseThrottleCacheKey
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from structlog.stdlib import get_logger

from apps.accounts.exceptions import ThrottleUnavailableError
from config.runtime import get_settings

if TYPE_CHECKING:
    from contextlib import AbstractAsyncContextManager
    from typing import Any

    from dmr import Controller
    from dmr.endpoint import Endpoint
    from dmr.serializer import BaseSerializer


_logger = get_logger("cms.auth")


class AuthThrottle(AsyncThrottle):
    """Translate Valkey (Redis protocol) failures at the admission and reporting boundaries."""

    @override
    async def __call__(
        self, endpoint: Endpoint, controller: Controller[BaseSerializer], lock: AbstractAsyncContextManager[Any, Any]
    ) -> None:
        try:
            await super().__call__(endpoint, controller, lock)
        except RedisError as exc:
            _logger.warning(
                "auth_throttle_unavailable", operation=endpoint.metadata.operation_id, cause=type(exc).__name__
            )
            raise ThrottleUnavailableError from exc

    @override
    async def report_usage(self, endpoint: Endpoint, controller: Controller[BaseSerializer]) -> dict[str, str]:
        try:
            return await super().report_usage(endpoint, controller)
        except RedisError as exc:
            _logger.warning(
                "auth_throttle_report_unavailable", operation=endpoint.metadata.operation_id, cause=type(exc).__name__
            )
            return {}


@dataclass(frozen=True, slots=True, kw_only=True)
class ClientAddr(BaseThrottleCacheKey):
    """IP клиента за Caddy.

    ``RemoteAddr`` из DMR читает ``REMOTE_ADDR``, а за прокси это IP самого
    Caddy — тогда все пользователи делят один лимит. Caddy по умолчанию
    **перезаписывает** ``X-Forwarded-For`` реальным IP клиента и игнорирует
    входящее значение (защита от спуфинга), поэтому первый хоп можно брать
    как ключ. Прямой доступ к Django минуя прокси в проде закрыт.
    """

    runs_before_auth: bool = True
    name: str = "ClientAddr"

    def __call__(
        self,
        endpoint: Endpoint,
        controller: Controller[BaseSerializer],
    ) -> str | None:
        """Вернуть IP клиента или None, если адрес определить нельзя."""
        forwarded = controller.request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",", 1)[0].strip() or None
        return controller.request.META.get("REMOTE_ADDR")


# Лимиты подобраны так, чтобы не душить легитимный flow, но остановить перебор.
# Valkey совместим с протоколом Redis, поэтому используется тот же клиент redis-py.
def _redis_client() -> Redis | None:
    url = get_settings().throttle_redis_url.get_secret_value()
    if not url:
        return None
    return Redis.from_url(
        url, socket_connect_timeout=1.0, socket_timeout=1.0, retry=Retry(NoBackoff(), 0), max_connections=64
    )


_client = _redis_client()


def _per_minute(limit: int) -> AuthThrottle:
    backend = AsyncRedis(_client) if _client is not None else None
    return AuthThrottle(limit, Rate.minute, cache_key=ClientAddr(), backend=backend)


START_THROTTLE = _per_minute(10)
CALLBACK_THROTTLE = _per_minute(20)
INVITATION_THROTTLE = _per_minute(30)
