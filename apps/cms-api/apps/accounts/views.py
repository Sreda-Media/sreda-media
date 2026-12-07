"""DMR-контроллеры auth-контракта `/api/v1/auth/` (спека § 5)."""

from dataclasses import replace
from http import HTTPStatus
from typing import Final, cast, final
from urllib.parse import urlencode

from asgiref.sync import sync_to_async
from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import get_token
from dmr import Body, Controller, HeaderSpec, Query, RedirectTo, ResponseSpec, modify
from dmr.endpoint import Endpoint
from dmr.plugins.pydantic import PydanticFastSerializer
from dmr_dishka import FromDishka, inject
from structlog.contextvars import get_contextvars
from structlog.stdlib import get_logger

from apps.accounts.auth import CMSSessionAsyncAuth
from apps.accounts.exceptions import (
    AccountDeactivatedError,
    IdentityConflictError,
    IdentityVerificationError,
    InvalidAuthFlowError,
    InvitationGoneError,
    InvitationRequiredError,
    ProviderDeniedError,
    ProviderUnavailableError,
    RoleAssignmentForbiddenError,
    ThrottleUnavailableError,
)
from apps.accounts.models import AuditEvent
from apps.accounts.policy import is_staff
from apps.accounts.schemas import (
    InvitationCreateSchema,
    InvitationResponseSchema,
    MeSchema,
    TelegramCallbackQuerySchema,
    TelegramStartResponseSchema,
    TelegramStartSchema,
)
from apps.accounts.services import InvitationService, LoginService, record_auth_failure
from apps.accounts.throttling import CALLBACK_THROTTLE, INVITATION_THROTTLE, START_THROTTLE
from apps.users.models import CustomUser
from config.api_controller import COMMON_PROBLEMS, ApiController

#: 303 — браузерный redirect, тела нет; Location документируется явно.
_REDIRECT_SPEC: Final = ResponseSpec(
    None,
    status_code=HTTPStatus.SEE_OTHER,
    headers={"Location": HeaderSpec(), "Cache-Control": HeaderSpec(required=False)},
    description="Переход в CMS или возврат на страницу входа. Сбой Valkey передаётся как auth_problem.",
)
_AUTH_THROTTLE_PROBLEMS = tuple(
    replace(
        spec,
        description="Сервис временно недоступен. Сбой Valkey имеет тип urn:cms:error:throttle-unavailable.",
    )
    if spec.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    else spec
    for spec in COMMON_PROBLEMS
)

#: Штатный Django login требует явно указанный backend при программном входе.
_AUTH_BACKEND = "django.contrib.auth.backends.ModelBackend"
_logger = get_logger("cms.auth")

#: Отказы, которые должны попасть в закрытый аудит как LOGIN_FAILED (спека § 6).
_AUTH_FAILURES = (
    ProviderDeniedError,
    ProviderUnavailableError,
    InvalidAuthFlowError,
    InvitationGoneError,
    InvitationRequiredError,
    IdentityVerificationError,
    IdentityConflictError,
    AccountDeactivatedError,
)


def _resolve_user(request: HttpRequest) -> CustomUser:
    """Разрешить ``SimpleLazyObject`` в sync-потоке и вернуть реальный пользователь."""
    lazy = request.user
    _ = lazy.pk  # инициирует LazyObject._setup() (запрос к БД) до выхода из sync-контекста
    wrapped = getattr(lazy, "_wrapped", lazy)
    return cast("CustomUser", wrapped if wrapped is not None else lazy)


async def _current_user(request: HttpRequest) -> CustomUser:
    """Текущий пользователь без обращения к ORM из async-контекста."""
    return await sync_to_async(_resolve_user, thread_sensitive=True)(request)


@final
class CsrfController(ApiController):
    """Bootstrap CSRF cookie для страницы входа React (Q5)."""

    csrf_exempt = False

    @modify(status_code=HTTPStatus.NO_CONTENT)
    async def get(self) -> None:
        """Выдать CSRF cookie до первого изменяющего POST."""
        get_token(self.request)


@final
class InvitationCollectionController(ApiController):
    """Выдача одноразовых приглашений редактором или администратором."""

    csrf_exempt = False
    auth = (CMSSessionAsyncAuth(),)
    throttling = (INVITATION_THROTTLE,)
    responses = _AUTH_THROTTLE_PROBLEMS

    @modify(status_code=HTTPStatus.CREATED)
    @inject
    async def post(
        self,
        parsed_body: Body[InvitationCreateSchema],
        invitation_service: FromDishka[InvitationService],
    ) -> InvitationResponseSchema:
        """Создать приглашение с ролью из разрешённой матрицы."""
        actor = await _current_user(self.request)
        try:
            invite_url = await sync_to_async(invitation_service.issue, thread_sensitive=True)(
                actor, parsed_body.role, parsed_body.ttl_seconds
            )
        except RoleAssignmentForbiddenError:
            await sync_to_async(record_auth_failure, thread_sensitive=True)(AuditEvent.Category.ACTION_DENIED)
            raise
        return InvitationResponseSchema(invite_url=invite_url)


@final
class TelegramStartController(ApiController):
    """Начало входа: анонимный POST, но с явным CSRF до аутентификации."""

    # Django middleware проверяет CSRF, т.к. DMR-контроллеры по умолчанию exempt.
    csrf_exempt = False
    throttling = (START_THROTTLE,)
    responses = _AUTH_THROTTLE_PROBLEMS

    @modify(status_code=HTTPStatus.OK)
    @inject
    async def post(
        self,
        parsed_body: Body[TelegramStartSchema | None] = None,
        login_service: FromDishka[LoginService] = None,  # type: ignore[assignment]
    ) -> TelegramStartResponseSchema:
        """Создать попытку в сессии и вернуть URL Telegram."""
        token = parsed_body.invitation_token if parsed_body is not None else None
        return_path = parsed_body.next if parsed_body is not None else None
        authorization_url = await login_service.begin(
            self.request.session, token, return_path, retry=parsed_body is not None and parsed_body.retry
        )
        return TelegramStartResponseSchema(authorization_url=authorization_url)


@final
class TelegramCallbackController(ApiController):
    """GET callback провайдера: одноразовая попытка, login и переход в /cms/."""

    csrf_exempt = False
    throttling = (CALLBACK_THROTTLE,)
    # 303 объявлен на уровне контроллера: @modify(extra_responses=...) в DMR 0.16
    # не наследует COMMON_PROBLEMS, поэтому problem+json пришлось задать явно.
    responses = (*_AUTH_THROTTLE_PROBLEMS, _REDIRECT_SPEC)

    @inject
    async def get(
        self,
        parsed_query: Query[TelegramCallbackQuerySchema],
        login_service: FromDishka[LoginService] = None,  # type: ignore[assignment]
    ) -> str:
        """Завершить OIDC-flow и перенаправить браузер в CMS или Django admin."""
        try:
            user, return_path = await login_service.complete(self.request.session, parsed_query)
        except _AUTH_FAILURES as exc:
            _logger.warning(
                "telegram_callback_failed",
                failure=type(exc).__name__,
                cause=type(exc.__cause__).__name__ if exc.__cause__ is not None else None,
            )
            await sync_to_async(record_auth_failure, thread_sensitive=True)(AuditEvent.Category.LOGIN_FAILED)
            raise
        user.backend = _AUTH_BACKEND
        await sync_to_async(django_login, thread_sensitive=True)(self.request, user)
        raise RedirectTo(return_path or "/cms/", status_code=HTTPStatus.SEE_OTHER)

    async def handle_async_error(
        self, endpoint: Endpoint, controller: Controller[PydanticFastSerializer], exc: Exception
    ) -> HttpResponse:
        """Показать ошибку навигации на странице входа, сохранив API-контракт."""
        response = await super().handle_async_error(endpoint, controller, exc)
        if self.request.headers.get("Sec-Fetch-Mode") != "navigate":
            return response
        error = {
            "auth_error": response.status_code,
            "request_id": get_contextvars().get("request_id", ""),
        }
        if isinstance(exc, ThrottleUnavailableError):
            error["auth_problem"] = "urn:cms:error:throttle-unavailable"
        query = urlencode(error)
        return self.to_error(
            None,
            status_code=HTTPStatus.SEE_OTHER,
            headers={"Location": f"/cms/login?{query}", "Cache-Control": "no-store"},
        )


@final
class MeController(ApiController):
    """Публичный профиль текущего активного сотрудника."""

    csrf_exempt = False
    auth = (CMSSessionAsyncAuth(),)

    @inject
    async def get(self) -> MeSchema:
        """Вернуть uid, отображаемое имя, роль и активность."""
        user = await _current_user(self.request)
        # Legacy ``member`` не получает CMS-доступ до явного сопоставления (спека § 4).
        if not is_staff(user):
            raise PermissionDenied
        return MeSchema(
            uid=user.uid,
            name=user.first_name or user.username,
            role=user.role,  # type: ignore[arg-type]
            is_active=user.is_active,
        )


@final
class LogoutController(ApiController):
    """Выход: очистка DB-сессии, прежняя cookie доступа не даёт."""

    csrf_exempt = False
    auth = (CMSSessionAsyncAuth(),)

    @modify(status_code=HTTPStatus.NO_CONTENT)
    async def post(self) -> None:
        """Очистить сессию текущего пользователя."""
        await sync_to_async(django_logout, thread_sensitive=True)(self.request)
