"""Порты и проверенные DTO границы OIDC (ADR 0011 § 3, спека § 3)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class VerifiedIdentity:
    """Проверенная identity из ID token; raw SDK-ответ наружу не уходит."""

    subject: str
    issuer: str
    telegram_id: int
    name: str
    preferred_username: str


class TelegramOidcPort(Protocol):
    """Адаптер Telegram OIDC: authorization URL и обмен кода."""

    async def build_authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        """Собрать URL согласия провайдера с PKCE S256."""
        ...

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> VerifiedIdentity:
        """Обменять код вне бизнес-транзакции и вернуть проверенную identity."""
        ...


class Clock(Protocol):
    """Явные часы для проверки сроков приглашений и попыток входа."""

    def now(self) -> datetime:
        """Текущее время в UTC."""
        ...

    def timestamp(self) -> int:
        """Текущий UNIX timestamp (для проверки exp/iat ID token)."""
        ...


class SystemClock:
    """Системные часы в UTC."""

    def now(self) -> datetime:
        """Текущее время в UTC."""
        return datetime.now(UTC)

    def timestamp(self) -> int:
        """Текущий UNIX timestamp."""
        return int(self.now().timestamp())
