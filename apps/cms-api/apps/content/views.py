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
    IfRevisionHeaders,
    InvalidTransitionProblem,
    PageFilter,
    PublishRequirementsProblem,
    RevisionMismatchProblem,
    RubricFilter,
    RubricList,
    StaffFilter,
    StaffList,
    StatusHistoryPage,
    TransitionHeaders,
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
    description="Непрозрачный сильный валидатор представления ресурса.",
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
_CONTENT_MUTATION_PROBLEMS: Final = (
    *_READ_PROBLEMS,
    ProblemSpec(RevisionMismatchProblem, status_code=HTTPStatus.PRECONDITION_FAILED),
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
        """Создать идею. Автор без responsible самоназначается.

        Дата сразу входит в deadline_changes. При сроке сегодня или раньше идея уже просрочена.
        Точный повтор с тем же ключом возвращает сохранённый ответ без повторного аудита и уведомлений.
        """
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
        """Перед записью из реестра или дашборда получить revision для If-Revision и allowed_transitions."""
        raise NotImplementedError

    @modify(
        operation_id="patchContent",
        headers={"ETag": _ETAG},
        extra_responses=_CONTENT_MUTATION_PROBLEMS,
    )
    async def patch(
        self,
        parsed_path: Path[ContentPath],
        parsed_body: Body[ContentPatch],
        parsed_headers: Headers[IfRevisionHeaders],
    ) -> ContentDetail:
        """Изменить рабочие поля без смены статуса и срока."""
        raise NotImplementedError


@final
class ContentDeadlineController(ContractController):
    """Контракт первичного назначения и переноса срока."""

    @modify(
        operation_id="putContentDeadline",
        headers={"ETag": _ETAG},
        extra_responses=_CONTENT_MUTATION_PROBLEMS,
    )
    async def put(
        self,
        parsed_path: Path[ContentPath],
        parsed_body: Body[DeadlineUpdate],
        parsed_headers: Headers[IfRevisionHeaders],
    ) -> ContentDetail:
        """Назначить срок или изменить его с обязательной причиной, включая дату из POST.

        Та же дата после проверки прав, статуса и ревизии возвращает 200 без изменений и уведомлений.
        """
        raise NotImplementedError


@final
class ContentTransitionController(ContractController):
    """Контракт команд редакционной FSM."""

    @modify(
        operation_id="transitionContent",
        status_code=HTTPStatus.OK,
        headers={"ETag": _ETAG},
        extra_responses=(*_CONTENT_MUTATION_PROBLEMS, _TRANSITION_CONFLICT),
    )
    async def post(
        self,
        parsed_path: Path[ContentPath],
        parsed_body: Body[TransitionRequest],
        parsed_headers: Headers[TransitionHeaders],
    ) -> ContentDetail:
        """Выполнить переход. При точном повторе передать исходные Idempotency-Key и If-Revision."""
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
class StaffCollectionController(ContractController):
    """Сотрудники для назначения и фильтра по ответственному."""

    @modify(operation_id="listStaff", headers={"Cache-Control": _CACHE_CONTROL})
    async def get(self, parsed_query: Query[StaffFilter]) -> StaffList:
        """Получить полный список для выбранной цели.

        assignment доступен активным author, trusted_author и editor и возвращает сотрудников этих ролей.
        filter доступен также observer и возвращает уникальных ответственных из всех видимых карточек,
        включая бывших сотрудников на опубликованных материалах. Для admin оба режима закрыты.
        Сортировка по display_name (ru-RU без учёта регистра), затем id ASC. Поиск на клиенте.
        """
        raise NotImplementedError


@final
class GuestAuthorCollectionController(ContractController):
    """Контракт чтения и создания гостевых авторов."""

    @modify(operation_id="listGuestAuthors", headers={"Cache-Control": _CACHE_CONTROL})
    async def get(self, parsed_query: Query[GuestAuthorFilter]) -> GuestAuthorPage:
        """Получить справочник гостевых подписей (author, trusted_author, editor, observer)."""
        raise NotImplementedError

    @modify(operation_id="createGuestAuthor", headers={"ETag": _ETAG})
    async def post(self, parsed_body: Body[GuestAuthorCreate]) -> GuestAuthor:
        """Создать гостевую подпись без CMS-аккаунта (только editor)."""
        raise NotImplementedError


@final
class GuestAuthorDetailController(ContractController):
    """Чтение и изменение гостевой подписи."""

    @modify(operation_id="getGuestAuthor", headers={"Cache-Control": _CACHE_CONTROL, "ETag": _ETAG})
    async def get(self, parsed_path: Path[GuestAuthorPath]) -> GuestAuthor:
        """Получить подпись и ETag перед редактированием (author, trusted_author, editor, observer)."""
        raise NotImplementedError

    @modify(
        operation_id="patchGuestAuthor",
        headers={"ETag": _ETAG},
        extra_responses=(*_READ_PROBLEMS, _ETAG_MISMATCH, _PRECONDITION_REQUIRED),
    )
    async def patch(
        self,
        parsed_path: Path[GuestAuthorPath],
        parsed_body: Body[GuestAuthorPatch],
        parsed_headers: Headers[IfMatchHeaders],
    ) -> GuestAuthor:
        """Изменить гостевую подпись без изменения прошлых публикаций (только editor).

        При 412 сохранить черновик, перечитать гостя и повторить с новым ETag после подтверждения редактора.
        """
        raise NotImplementedError
