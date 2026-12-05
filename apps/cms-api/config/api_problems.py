import logging
import sys
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import singledispatch
from http import HTTPStatus
from typing import Annotated, TypedDict

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils.deprecation import MiddlewareMixin
from django.views.csrf import csrf_failure
from dmr.exceptions import (
    NotAcceptableError,
    NotAuthenticatedError,
    RequestSerializationError,
    TooManyRequestsError,
    ValidationError,
)
from dmr.problem_details import ProblemDetailsError
from pydantic import BaseModel, ConfigDict, Field
from structlog.contextvars import get_contextvars

from apps.accounts.exceptions import (
    AccountDeactivatedError,
    IdentityConflictError,
    IdentityVerificationError,
    InvalidAuthFlowError,
    InvitationGoneError,
    InvitationRequiredError,
    ProviderDeniedError,
    ProviderUnavailableError,
    ThrottleUnavailableError,
)
from apps.accounts.exceptions import (
    RoleAssignmentForbiddenError as InvitationRoleForbiddenError,
)
from apps.users.exceptions import RoleAssignmentForbiddenError, UsernameAlreadyExistsError, UserNotFoundError
from config.error_reporting import remember_exception


class ErrorCode(StrEnum):
    MALFORMED_REQUEST = "urn:cms:error:malformed-request"
    VALIDATION_FAILED = "urn:cms:error:validation-failed"
    PERMISSION_DENIED = "urn:cms:error:permission-denied"
    ROLE_ASSIGNMENT_FORBIDDEN = "urn:cms:error:role-assignment-forbidden"
    CSRF_FAILED = "urn:cms:error:csrf-failed"
    NOT_FOUND = "urn:cms:error:not-found"
    METHOD_NOT_ALLOWED = "urn:cms:error:method-not-allowed"
    NOT_ACCEPTABLE = "urn:cms:error:not-acceptable"
    USERNAME_ALREADY_EXISTS = "urn:cms:error:username-already-exists"
    INTERNAL_ERROR = "urn:cms:error:internal-error"
    # --- AUTH-01–04 (docs/specs/auth-telegram-oidc.md § 6) ---
    INVALID_AUTH_FLOW = "urn:cms:error:invalid-auth-flow"
    UNAUTHORIZED = "urn:cms:error:unauthorized"
    INVITATION_GONE = "urn:cms:error:invitation-gone"
    INVITATION_REQUIRED = "urn:cms:error:invitation-required"
    IDENTITY_CONFLICT = "urn:cms:error:identity-conflict"
    ACCOUNT_DEACTIVATED = "urn:cms:error:account-deactivated"
    PROVIDER_DENIED = "urn:cms:error:provider-denied"
    PROVIDER_UNAVAILABLE = "urn:cms:error:provider-unavailable"
    THROTTLE_UNAVAILABLE = "urn:cms:error:throttle-unavailable"
    TOO_MANY_REQUESTS = "urn:cms:error:too-many-requests"


class FieldError(TypedDict):
    loc: list[str | int]
    msg: str
    code: str


class ProblemDetails(TypedDict):
    type: str
    title: str
    detail: str
    status: int
    instance: str
    request_id: str


class ValidationProblemDetails(ProblemDetails):
    errors: Annotated[list[FieldError], Field(min_length=1)]


class ProblemExtensions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ValidationExtensions(ProblemExtensions):
    errors: Annotated[list[FieldError], Field(min_length=1)]


@dataclass(frozen=True, slots=True)
class Problem:
    code: StrEnum
    status: HTTPStatus
    title: str
    detail: str
    level: int = logging.INFO
    extensions: ProblemExtensions | None = None


MALFORMED = Problem(
    ErrorCode.MALFORMED_REQUEST, HTTPStatus.BAD_REQUEST, "Некорректный запрос", "Проверьте формат запроса."
)
VALIDATION = Problem(
    ErrorCode.VALIDATION_FAILED, HTTPStatus.UNPROCESSABLE_ENTITY, "Ошибка валидации", "Проверьте указанные поля."
)
FORBIDDEN = Problem(
    ErrorCode.PERMISSION_DENIED,
    HTTPStatus.FORBIDDEN,
    "Доступ запрещён",
    "Недостаточно прав для операции.",
    logging.WARNING,
)
ROLE = Problem(
    ErrorCode.ROLE_ASSIGNMENT_FORBIDDEN,
    HTTPStatus.FORBIDDEN,
    "Назначение роли запрещено",
    "Выберите разрешённую роль.",
    logging.WARNING,
)
CSRF = Problem(
    ErrorCode.CSRF_FAILED,
    HTTPStatus.FORBIDDEN,
    "Ошибка защиты CSRF",
    "Проверка CSRF запроса не пройдена.",
    logging.WARNING,
)
NOT_FOUND = Problem(ErrorCode.NOT_FOUND, HTTPStatus.NOT_FOUND, "Ресурс не найден", "Запрошенный ресурс не найден.")
METHOD = Problem(
    ErrorCode.METHOD_NOT_ALLOWED,
    HTTPStatus.METHOD_NOT_ALLOWED,
    "Метод не разрешён",
    "Используйте один из методов в заголовке Allow.",
)
ACCEPT = Problem(
    ErrorCode.NOT_ACCEPTABLE, HTTPStatus.NOT_ACCEPTABLE, "Формат ответа недоступен", "Проверьте заголовок Accept."
)
CONFLICT = Problem(
    ErrorCode.USERNAME_ALREADY_EXISTS,
    HTTPStatus.CONFLICT,
    "Имя пользователя занято",
    "Выберите другое имя пользователя.",
    logging.WARNING,
)
INTERNAL = Problem(
    ErrorCode.INTERNAL_ERROR,
    HTTPStatus.INTERNAL_SERVER_ERROR,
    "Внутренняя ошибка",
    "Сообщите службе поддержки идентификатор запроса.",
    logging.ERROR,
)

# --- AUTH: безопасные категории без деталей проверки токена (ADR 0019, спека § 6) ---
INVALID_FLOW = Problem(
    ErrorCode.INVALID_AUTH_FLOW,
    HTTPStatus.BAD_REQUEST,
    "Некорректная попытка входа",
    "Начните вход заново.",
    logging.WARNING,
)
UNAUTHORIZED = Problem(
    ErrorCode.UNAUTHORIZED,
    HTTPStatus.UNAUTHORIZED,
    "Требуется вход",
    "Сессия отсутствует или identity не проверена.",
    logging.WARNING,
)
INVITE_GONE = Problem(
    ErrorCode.INVITATION_GONE,
    HTTPStatus.GONE,
    "Приглашение недействительно",
    "Срок действия истёк, приглашение отозвано или уже использовано.",
    logging.WARNING,
)
INVITE_REQUIRED = Problem(
    ErrorCode.INVITATION_REQUIRED,
    HTTPStatus.FORBIDDEN,
    "Требуется приглашение",
    "Вход в CMS доступен только приглашённым сотрудникам.",
    logging.WARNING,
)
IDENTITY_CONFLICT = Problem(
    ErrorCode.IDENTITY_CONFLICT,
    HTTPStatus.FORBIDDEN,
    "Конфликт учётной записи",
    "Обратитесь к администратору: автоматическое объединение аккаунтов запрещено.",
    logging.WARNING,
)
DEACTIVATED = Problem(
    ErrorCode.ACCOUNT_DEACTIVATED,
    HTTPStatus.FORBIDDEN,
    "Учётная запись деактивирована",
    "Доступ в CMS прекращён.",
    logging.WARNING,
)
PROVIDER_DENIED = Problem(
    ErrorCode.PROVIDER_DENIED,
    HTTPStatus.FORBIDDEN,
    "Вход отклонён",
    "Провайдер отклонил авторизацию. Попробуйте начать вход заново.",
    logging.WARNING,
)
PROVIDER_UNAVAILABLE = Problem(
    ErrorCode.PROVIDER_UNAVAILABLE,
    HTTPStatus.SERVICE_UNAVAILABLE,
    "Telegram временно недоступен",
    "Повторите попытку позже.",
    logging.ERROR,
)
TOO_MANY_REQUESTS = Problem(
    ErrorCode.TOO_MANY_REQUESTS,
    HTTPStatus.TOO_MANY_REQUESTS,
    "Слишком много попыток",
    "Повторите попытку позже.",
    logging.WARNING,
)


@singledispatch
def map_error(exc: Exception) -> Problem:
    return INTERNAL


@map_error.register
def _(exc: RoleAssignmentForbiddenError | InvitationRoleForbiddenError) -> Problem:
    return ROLE


@map_error.register
def _(exc: UsernameAlreadyExistsError) -> Problem:
    return CONFLICT


@map_error.register
def _(exc: PermissionDenied) -> Problem:
    return FORBIDDEN


@map_error.register
def _(exc: UserNotFoundError | Http404) -> Problem:
    return NOT_FOUND


@map_error.register
def _(exc: NotAcceptableError) -> Problem:
    return ACCEPT


@map_error.register
def _(exc: NotAuthenticatedError) -> Problem:
    return UNAUTHORIZED


@map_error.register
def _(exc: RequestSerializationError) -> Problem:
    return MALFORMED


@map_error.register
def _(exc: ValidationError) -> Problem:
    if exc.status_code != HTTPStatus.BAD_REQUEST:
        return INTERNAL
    return replace(VALIDATION, extensions=ValidationExtensions(errors=_field_errors(exc)))


@map_error.register
def _(exc: InvalidAuthFlowError) -> Problem:
    return INVALID_FLOW


@map_error.register
def _(exc: IdentityVerificationError) -> Problem:
    return UNAUTHORIZED


@map_error.register
def _(exc: InvitationGoneError) -> Problem:
    return INVITE_GONE


@map_error.register
def _(exc: InvitationRequiredError) -> Problem:
    return INVITE_REQUIRED


@map_error.register
def _(exc: IdentityConflictError) -> Problem:
    return IDENTITY_CONFLICT


@map_error.register
def _(exc: AccountDeactivatedError) -> Problem:
    return DEACTIVATED


@map_error.register
def _(exc: ProviderDeniedError) -> Problem:
    return PROVIDER_DENIED


@map_error.register
def _(exc: ProviderUnavailableError) -> Problem:
    return PROVIDER_UNAVAILABLE


@map_error.register
def _(exc: ThrottleUnavailableError) -> Problem:
    return Problem(
        ErrorCode.THROTTLE_UNAVAILABLE,
        HTTPStatus.SERVICE_UNAVAILABLE,
        "Вход временно недоступен",
        "Попробуйте позже.",
        logging.WARNING,
    )


@map_error.register
def _(exc: TooManyRequestsError) -> Problem:
    return TOO_MANY_REQUESTS


def _field_errors(exc: ValidationError) -> list[FieldError]:
    fields = {
        "username",
        "password",
        "role",
        "email",
        "user_id",
        "limit",
        "roles",
        "usernames",
        "search",
        "X-Client-Version",
        "ttl_seconds",
        "invitation_token",
        "code",
        "state",
        "error",
        "error_description",
    }
    locations = {"parsed_body": "body", "parsed_query": "query", "parsed_path": "path", "parsed_headers": "headers"}
    errors: list[FieldError] = []
    for item in exc.payload:
        loc: list[str | int] = []
        for part in item.get("loc", []):
            if isinstance(part, int) or part in fields:
                loc.append(part)
            elif part in locations:
                loc.append(locations[part])
            elif part.isascii() and part.isdecimal() and len(part) <= len(str(sys.maxsize)):
                loc.append(int(part))
        missing = item["msg"] == "Field required"
        errors.append(
            {
                "loc": loc,
                "msg": "Обязательное поле." if missing else "Недопустимое значение.",
                "code": "required" if missing else "invalid",
            }
        )
    return errors


class ProblemResponse(JsonResponse):
    def __init__(self, problem: Problem, *, for_dmr: bool = False) -> None:
        self.problem = problem
        self.error_frames: list[str] = []
        request_id = get_contextvars()["request_id"]
        extra = problem.extensions.model_dump(mode="json") if problem.extensions else {}
        extra["request_id"] = request_id
        payload = ProblemDetailsError(
            problem.detail,
            title=problem.title,
            type=problem.code,
            instance=f"urn:uuid:{request_id}",
            status_code=problem.status,
            extra=extra,
        ).raw_data
        # PydanticFastSerializer validates JSON internally. The middleware sets the wire media type.
        super().__init__(
            payload,
            status=problem.status,
            content_type="application/json" if for_dmr else ProblemDetailsError.content_type,
        )


def endpoint_error(request: HttpRequest, exc: Exception) -> ProblemResponse:
    problem = map_error(exc)
    if problem == INTERNAL:
        remember_exception(request, exc)
    return ProblemResponse(problem, for_dmr=True)


def api_csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponse:
    if request.path_info.startswith("/api/v1/"):
        return ProblemResponse(CSRF)
    return csrf_failure(request, reason=reason)


class ApiProblemMiddleware(MiddlewareMixin):
    """Complete the public error response after DMR validation and Django exception handling."""

    def process_response(self, request: HttpRequest, response: HttpResponse) -> HttpResponse:
        if response.status_code < HTTPStatus.BAD_REQUEST or not request.path_info.startswith("/api/v1/"):
            return response
        if isinstance(response, ProblemResponse):
            if response.problem == INTERNAL:
                response.error_frames = request.META.get("cms.error_frames", [])
            response["Content-Type"] = ProblemDetailsError.content_type
            return response
        # Includes Django resolver/debug pages and DMR's last-chance output validation errors (422).
        by_status: dict[int, Problem] = {
            HTTPStatus.BAD_REQUEST: MALFORMED,
            HTTPStatus.UNAUTHORIZED: UNAUTHORIZED,
            HTTPStatus.FORBIDDEN: FORBIDDEN,
            HTTPStatus.NOT_FOUND: NOT_FOUND,
            HTTPStatus.METHOD_NOT_ALLOWED: METHOD,
            HTTPStatus.GONE: INVITE_GONE,
            HTTPStatus.TOO_MANY_REQUESTS: TOO_MANY_REQUESTS,
            HTTPStatus.SERVICE_UNAVAILABLE: PROVIDER_UNAVAILABLE,
        }
        problem = by_status.get(response.status_code, INTERNAL)
        replacement = ProblemResponse(problem)
        if problem == INTERNAL:
            replacement.error_frames = request.META.get("cms.error_frames", [])
        for name, value in response.headers.items():
            if name.lower() not in {"content-type", "content-length", "content-encoding", "etag"}:
                replacement[name] = value
        replacement.cookies.update(response.cookies)
        return replacement
