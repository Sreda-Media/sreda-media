"""Dishka-providers accounts (ADR 0011 § 6): APP — адаптер, REQUEST — сервисы."""

from collections.abc import AsyncIterator

from dishka import Provider, Scope, provide

from apps.accounts.adapters.telegram_oidc import TelegramOidcAdapter
from apps.accounts.ports import Clock, SystemClock, TelegramOidcPort
from apps.accounts.services import AccountAdminService, InvitationService, LoginService
from config.runtime import AppSettings


class AccountsProvider(Provider):
    """Граф зависимостей auth-слайса."""

    @provide(scope=Scope.APP)
    def provide_clock(self) -> Clock:
        """Явные часы для сроков приглашений, попыток и ID token."""
        return SystemClock()

    @provide(scope=Scope.APP)
    async def provide_oidc_port(self, settings: AppSettings, clock: Clock) -> AsyncIterator[TelegramOidcPort]:
        """HTTP-клиент доверенного issuer живёт в APP-scope и закрывается при shutdown."""
        adapter = TelegramOidcAdapter(settings, clock)
        yield adapter
        await adapter.aclose()

    @provide(scope=Scope.REQUEST)
    def provide_invitation_service(self, settings: AppSettings, clock: Clock) -> InvitationService:
        """Use case выдачи приглашений."""
        return InvitationService(settings, clock)

    @provide(scope=Scope.REQUEST)
    def provide_login_service(self, oidc: TelegramOidcPort, settings: AppSettings, clock: Clock) -> LoginService:
        """Use case входа через Telegram OIDC."""
        return LoginService(oidc, settings, clock)

    @provide(scope=Scope.REQUEST)
    def provide_account_admin_service(self, clock: Clock) -> AccountAdminService:
        """Use case управления учётными записями."""
        return AccountAdminService(clock)
