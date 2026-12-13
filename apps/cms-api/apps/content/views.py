"""Contract-only DMR controllers; these views are not mounted in production."""

from http import HTTPStatus
from typing import Final, final

from dmr import Body, Headers, HeaderSpec, Path, Query, modify

from apps.accounts.auth import CMSSessionAsyncAuth
from apps.content.schemas import (
    ContentCreate,
    ContentDetail,
    ContentFilter,
    ContentPage,
    ContentPatch,
    ContentPath,
    ContentProblemDetails,
    ContentValidationProblem,
    Dashboard,
    DashboardFilter,
    DeadlineUpdate,
    EtagMismatchProblem,
    GuestAuthor,
    GuestAuthorCreate,
    GuestAuthorFilter,
    GuestAuthorPage,
    GuestAuthorPatch,
    GuestAuthorPath,
    IdempotencyHeaders,
    IfMatchHeaders,
    InvalidTransitionProblem,
    MutationHeaders,
    PageFilter,
    PublishRequirementsProblem,
    RubricFilter,
    RubricList,
    StatusHistoryPage,
    TransitionRequest,
)
from config.api_controller import COMMON_PROBLEMS, ApiController, ProblemSpec

_CACHE_CONTROL: Final = HeaderSpec(
    required=True,
    description="Ответ зависит от прав сотрудника и текущего состояния плана. Не сохранять в HTTP-кешах.",
    example="private, no-store",
    skip_validation=True,
)
_ETAG: Final = HeaderSpec(
    required=True,
    description="Текущая ревизия ресурса.",
    example='"8"',
    skip_validation=True,
)
_RETRY_AFTER: Final = HeaderSpec(required=False, description="Через сколько секунд повторить запрос.", example="1")
_ETAG_MISMATCH: Final = ProblemSpec(
    EtagMismatchProblem,
    status_code=HTTPStatus.PRECONDITION_FAILED,
    headers={"ETag": _ETAG},
)
_PRECONDITION_REQUIRED: Final = ProblemSpec(ContentProblemDetails, status_code=HTTPStatus.PRECONDITION_REQUIRED)
_CONTENT_VALIDATION: Final = ProblemSpec(
    ContentValidationProblem | PublishRequirementsProblem | ContentProblemDetails,
    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
)
_CREATE_CONFLICT: Final = ProblemSpec(
    ContentProblemDetails,
    status_code=HTTPStatus.CONFLICT,
    headers={"Retry-After": _RETRY_AFTER},
)
_TRANSITION_CONFLICT: Final = ProblemSpec(
    InvalidTransitionProblem | ContentProblemDetails,
    status_code=HTTPStatus.CONFLICT,
    headers={"Retry-After": _RETRY_AFTER},
)

# DMR requires one response declaration per status; unions keep ADR error subtypes distinct.
_COMMON_STATUSES: Final = {
    HTTPStatus.BAD_REQUEST,
    HTTPStatus.UNAUTHORIZED,
    HTTPStatus.FORBIDDEN,
    HTTPStatus.NOT_FOUND,
    HTTPStatus.METHOD_NOT_ALLOWED,
    HTTPStatus.NOT_ACCEPTABLE,
    HTTPStatus.INTERNAL_SERVER_ERROR,
}
_BASE_PROBLEMS: Final = tuple(spec for spec in COMMON_PROBLEMS if spec.status_code in _COMMON_STATUSES)
_READ_PROBLEMS: Final = (*_BASE_PROBLEMS, _CONTENT_VALIDATION)
_MUTATION_PROBLEMS: Final = (
    *_READ_PROBLEMS,
    _ETAG_MISMATCH,
    _PRECONDITION_REQUIRED,
)
_CREATE_PROBLEMS: Final = (*_READ_PROBLEMS, _CREATE_CONFLICT)


class ContractController(ApiController):
    """Базовый контроллер design-first контракта, не подключённый к runtime."""

    is_abstract = True
    csrf_exempt = False
    auth = (CMSSessionAsyncAuth(),)
    responses = _READ_PROBLEMS


@final
class ContentCollectionController(ContractController):
    """Контракт реестра и создания материалов."""

    @modify(operation_id="listContents", headers={"Cache-Control": _CACHE_CONTROL})
    async def get(self, parsed_query: Query[ContentFilter]) -> ContentPage:
        """Получить видимый actor реестр с фильтрами и пагинацией."""
        raise NotImplementedError

    @modify(
        operation_id="createContent",
        headers={"ETag": _ETAG},
        extra_responses=_CREATE_PROBLEMS,
    )
    async def post(
        self,
        parsed_body: Body[ContentCreate],
        parsed_headers: Headers[IdempotencyHeaders],
    ) -> ContentDetail:
        """Создать идею; автор без responsible самоназначается."""
        raise NotImplementedError


@final
class ContentDashboardController(ContractController):
    """Контракт BFF-проекции dashboard (Should)."""

    @modify(
        operation_id="getContentDashboard",
        headers={"Cache-Control": _CACHE_CONTROL},
        x_extensions={"x-sreda-priority": "should"},
    )
    async def get(self, parsed_query: Query[DashboardFilter]) -> Dashboard:
        """Получить ближайшие, просроченные и недавно опубликованные материалы."""
        raise NotImplementedError


@final
class ContentDetailController(ContractController):
    """Контракт детальной карточки и рабочих полей."""

    @modify(operation_id="getContent", headers={"Cache-Control": _CACHE_CONTROL, "ETag": _ETAG})
    async def get(self, parsed_path: Path[ContentPath]) -> ContentDetail:
        """Получить карточку, историю сроков и доступные actor переходы."""
        raise NotImplementedError

    @modify(
        operation_id="patchContent",
        headers={"ETag": _ETAG},
        extra_responses=_MUTATION_PROBLEMS,
    )
    async def patch(
        self,
        parsed_path: Path[ContentPath],
        parsed_body: Body[ContentPatch],
        parsed_headers: Headers[IfMatchHeaders],
    ) -> ContentDetail:
        """Изменить рабочие поля без смены статуса и срока."""
        raise NotImplementedError


@final
class ContentDeadlineController(ContractController):
    """Контракт первичного назначения и переноса срока."""

    @modify(
        operation_id="putContentDeadline",
        headers={"ETag": _ETAG},
        extra_responses=_MUTATION_PROBLEMS,
    )
    async def put(
        self,
        parsed_path: Path[ContentPath],
        parsed_body: Body[DeadlineUpdate],
        parsed_headers: Headers[IfMatchHeaders],
    ) -> ContentDetail:
        """Назначить или перенести срок с записью DeadlineChangeAuditLog."""
        raise NotImplementedError


@final
class ContentTransitionController(ContractController):
    """Контракт команд редакционной FSM."""

    @modify(
        operation_id="transitionContent",
        status_code=HTTPStatus.OK,
        headers={"ETag": _ETAG},
        extra_responses=(*_MUTATION_PROBLEMS, _TRANSITION_CONFLICT),
    )
    async def post(
        self,
        parsed_path: Path[ContentPath],
        parsed_body: Body[TransitionRequest],
        parsed_headers: Headers[MutationHeaders],
    ) -> ContentDetail:
        """Выполнить разрешённый actor переход с защитой от повторов."""
        raise NotImplementedError


@final
class ContentStatusHistoryController(ContractController):
    """Контракт истории переходов (Should)."""

    @modify(
        operation_id="getContentStatusHistory",
        headers={"Cache-Control": _CACHE_CONTROL},
        x_extensions={"x-sreda-priority": "should"},
    )
    async def get(
        self,
        parsed_path: Path[ContentPath],
        parsed_query: Query[PageFilter],
    ) -> StatusHistoryPage:
        """Получить append-only историю who/when/from/to."""
        raise NotImplementedError


@final
class RubricCollectionController(ContractController):
    """Контракт чтения рубрик."""

    @modify(operation_id="listRubrics", headers={"Cache-Control": _CACHE_CONTROL})
    async def get(self, parsed_query: Query[RubricFilter]) -> RubricList:
        """Получить рубрики; include_inactive=true доступен только editor."""
        raise NotImplementedError


@final
class GuestAuthorCollectionController(ContractController):
    """Контракт чтения и создания гостевых авторов."""

    @modify(operation_id="listGuestAuthors", headers={"Cache-Control": _CACHE_CONTROL})
    async def get(self, parsed_query: Query[GuestAuthorFilter]) -> GuestAuthorPage:
        """Получить справочник гостевых подписей."""
        raise NotImplementedError

    @modify(operation_id="createGuestAuthor", headers={"ETag": _ETAG})
    async def post(self, parsed_body: Body[GuestAuthorCreate]) -> GuestAuthor:
        """Создать гостевую подпись без CMS-аккаунта (только editor)."""
        raise NotImplementedError


@final
class GuestAuthorDetailController(ContractController):
    """Контракт изменения гостевой подписи."""

    @modify(
        operation_id="patchGuestAuthor",
        headers={"ETag": _ETAG},
        extra_responses=_MUTATION_PROBLEMS,
    )
    async def patch(
        self,
        parsed_path: Path[GuestAuthorPath],
        parsed_body: Body[GuestAuthorPatch],
        parsed_headers: Headers[IfMatchHeaders],
    ) -> GuestAuthor:
        """Изменить гостевую подпись без изменения прошлых публикаций."""
        raise NotImplementedError
