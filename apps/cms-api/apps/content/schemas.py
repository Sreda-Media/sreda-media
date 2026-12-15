"""Transport DTO for the design-first CMS 0.2 content contract."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, ClassVar, Literal, Self, cast

import pydantic


class ContentKind(StrEnum):
    ARTICLE = "article"
    VIDEO = "video"
    PODCAST = "podcast"
    POST = "post"


class ContentStatus(StrEnum):
    IDEA = "idea"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    CHANGES_REQUESTED = "changes_requested"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    CANCELLED = "cancelled"


class TransitionAction(StrEnum):
    START_WORK = "start_work"
    SUBMIT_FOR_REVIEW = "submit_for_review"
    REQUEST_CHANGES = "request_changes"
    APPROVE = "approve"
    SCHEDULE = "schedule"
    PUBLISH = "publish"
    CANCEL = "cancel"


NonEmptyText = Annotated[str, pydantic.StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Slug = Annotated[str, pydantic.StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=80)]
Reason = Annotated[str, pydantic.StringConstraints(strip_whitespace=True, max_length=1000)]
Signature = Annotated[str, pydantic.StringConstraints(strip_whitespace=True, max_length=500)]
PageNumber = Annotated[int, pydantic.Field(ge=1)]
PageSize = Annotated[int, pydantic.Field(ge=1, le=100)]
SectionLimit = Annotated[int, pydantic.Field(ge=1, le=50)]
Revision = Annotated[int, pydantic.Field(ge=1)]
SearchText = Annotated[str, pydantic.StringConstraints(max_length=200)]
PublicationUrl = Annotated[pydantic.HttpUrl, pydantic.Field(max_length=2048)]


class ContractModel(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid", populate_by_name=True)


class Actor(ContractModel):
    id: uuid.UUID = pydantic.Field(description="Публичный UUID сотрудника, совпадает с MeSchema.uid.")
    display_name: str


class Rubric(ContractModel):
    id: uuid.UUID
    name: str
    slug: Slug
    is_active: bool


class GuestAuthor(ContractModel):
    id: uuid.UUID
    display_name: NonEmptyText
    signature: Signature | None
    url: PublicationUrl | None
    revision: Revision = pydantic.Field(description="Для If-Match используйте ETag из GET гостя по UUID.")


class DeadlineChange(ContractModel):
    previous_date: date | None
    new_date: date
    reason: Reason | None
    changed_by: Actor
    changed_at: datetime


class StatusChange(ContractModel):
    from_status: ContentStatus
    to_status: ContentStatus
    changed_by: Actor
    changed_at: datetime


class ContentSummary(ContractModel):
    id: uuid.UUID
    slug: Slug
    title: NonEmptyText
    kind: ContentKind
    status: ContentStatus
    rubric: Rubric | None
    responsible: Actor | None
    coauthors: list[Actor]
    guest_authors: list[GuestAuthor]
    planned_date: date | None
    publication_url: PublicationUrl | None
    is_overdue: bool
    revision: Revision
    published_at: datetime | None


class ContentDetail(ContentSummary):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "examples": [
                {
                    "id": "eb76e4c2-c8d4-4c1f-9d3f-e255931a68e2",
                    "slug": "kak-rabotali-perfokarty",
                    "title": "Как работали перфокарты",
                    "kind": "video",
                    "status": "idea",
                    "rubric": None,
                    "responsible": None,
                    "coauthors": [],
                    "guest_authors": [],
                    "planned_date": "2026-11-30",
                    "publication_url": None,
                    "is_overdue": False,
                    "revision": 1,
                    "published_at": None,
                    "allowed_transitions": ["cancel"],
                    "deadline_changes": [
                        {
                            "previous_date": None,
                            "new_date": "2026-11-30",
                            "reason": None,
                            "changed_by": {
                                "id": "c0b94c38-1493-4284-9602-7aa4a48803b2",
                                "display_name": "Анна",
                            },
                            "changed_at": "2026-11-26T04:00:00Z",
                        }
                    ],
                    "created_at": "2026-11-26T04:00:00Z",
                    "updated_at": "2026-11-26T04:00:00Z",
                }
            ]
        },
    )

    allowed_transitions: list[TransitionAction]
    deadline_changes: list[DeadlineChange] = pydantic.Field(
        description="Полная история от первого назначения. Порядок changed_at ASC, затем ревизия срока ASC."
    )
    created_at: datetime
    updated_at: datetime


class ContentPage(ContractModel):
    items: list[ContentSummary]
    page: PageNumber
    page_size: PageSize
    total: Annotated[int, pydantic.Field(ge=0)]
    total_pages: Annotated[int, pydantic.Field(ge=0)]


class StatusHistoryPage(ContractModel):
    items: list[StatusChange]
    page: PageNumber
    page_size: PageSize
    total: Annotated[int, pydantic.Field(ge=0)]
    total_pages: Annotated[int, pydantic.Field(ge=0)]


class GuestAuthorPage(ContractModel):
    items: list[GuestAuthor]
    page: PageNumber
    page_size: PageSize
    total: Annotated[int, pydantic.Field(ge=0)]
    total_pages: Annotated[int, pydantic.Field(ge=0)]


class DashboardSection(ContractModel):
    items: list[ContentSummary]
    total: Annotated[int, pydantic.Field(ge=0)]
    query: str


class Dashboard(ContractModel):
    upcoming: DashboardSection
    overdue: DashboardSection
    recently_published: DashboardSection


class RubricList(ContractModel):
    items: list[Rubric]


class StaffList(ContractModel):
    items: list[Actor]


class ContentCreate(ContractModel):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "examples": [
                {
                    "title": "Как работали перфокарты",
                    "kind": "video",
                    "rubric_id": None,
                    "responsible_id": None,
                    "coauthor_ids": [],
                    "guest_author_ids": [],
                    "planned_date": "2026-11-30",
                    "publication_url": None,
                }
            ]
        },
    )

    title: NonEmptyText
    kind: ContentKind
    slug: Slug | None = None
    rubric_id: uuid.UUID | None = None
    responsible_id: uuid.UUID | None = None
    coauthor_ids: set[uuid.UUID] = pydantic.Field(default_factory=set)
    guest_author_ids: set[uuid.UUID] = pydantic.Field(default_factory=set)
    planned_date: date | None = pydantic.Field(
        default=None,
        description="Дата создаёт первую запись истории и ревизию срока для NOTIF-01. Допустимы сегодня и прошлое.",
    )
    publication_url: PublicationUrl | None = None


class ContentPatch(ContractModel):
    """At least one field is required; null is valid only where state allows it."""

    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "minProperties": 1,
            "examples": [{"publication_url": "https://www.youtube.com/watch?v=abcdefghijk"}],
        },
    )

    title: NonEmptyText = pydantic.Field(default_factory=lambda: cast(NonEmptyText, None))
    kind: ContentKind = pydantic.Field(default_factory=lambda: cast(ContentKind, None))
    rubric_id: uuid.UUID | None = None
    responsible_id: uuid.UUID | None = None
    coauthor_ids: set[uuid.UUID] = pydantic.Field(default_factory=set)
    guest_author_ids: set[uuid.UUID] = pydantic.Field(default_factory=set)
    publication_url: PublicationUrl | None = None

    @pydantic.model_validator(mode="after")
    def at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Передайте хотя бы одно поле для изменения.")
        return self


class DeadlineUpdate(ContractModel):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "examples": [
                {"planned_date": "2026-11-30", "change_reason": "Съёмку перенесли на выходные"},
                {"planned_date": "2026-11-30", "change_reason": None},
            ]
        },
    )

    planned_date: date
    change_reason: Reason | None = None


class TransitionRequest(ContractModel):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={"examples": [{"action": "publish"}]},
    )

    action: TransitionAction


class GuestAuthorCreate(ContractModel):
    display_name: NonEmptyText
    signature: Signature | None = None
    url: PublicationUrl | None = None


class GuestAuthorPatch(ContractModel):
    model_config = pydantic.ConfigDict(extra="forbid", populate_by_name=True, json_schema_extra={"minProperties": 1})

    display_name: NonEmptyText = pydantic.Field(default_factory=lambda: cast(NonEmptyText, None))
    signature: Signature | None = None
    url: PublicationUrl | None = None

    @pydantic.model_validator(mode="after")
    def at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Передайте хотя бы одно поле для изменения.")
        return self


class ContentPath(ContractModel):
    content_id: uuid.UUID


class GuestAuthorPath(ContractModel):
    guest_id: uuid.UUID


class ContentFilter(ContractModel):
    __dmr_force_list__: ClassVar[frozenset[str]] = frozenset(("kind", "status"))

    page: PageNumber = 1
    page_size: PageSize = 50
    kind: list[ContentKind] = pydantic.Field(default_factory=list)
    status: list[ContentStatus] = pydantic.Field(default_factory=list)
    responsible_id: uuid.UUID | None = None
    rubric_id: uuid.UUID | None = None
    overdue: bool = False
    search: SearchText | None = None


class PageFilter(ContractModel):
    page: PageNumber = 1
    page_size: PageSize = 50


class DashboardFilter(ContractModel):
    limit: SectionLimit = 10


class RubricFilter(ContractModel):
    include_inactive: bool = False


class StaffFilter(ContractModel):
    purpose: Literal["assignment", "filter"]


class GuestAuthorFilter(PageFilter):
    search: SearchText | None = None


class IfMatchHeaders(ContractModel):
    if_match: str = pydantic.Field(alias="If-Match", description="ETag из GET гостя по UUID, включая кавычки.")


class IfRevisionHeaders(ContractModel):
    if_revision: Revision = pydantic.Field(alias="If-Revision", description="revision из GET карточки.")


class IdempotencyHeaders(ContractModel):
    idempotency_key: uuid.UUID = pydantic.Field(alias="Idempotency-Key")


class TransitionHeaders(IfRevisionHeaders, IdempotencyHeaders):
    pass


class ContentProblemDetails(ContractModel):
    type: str
    title: str
    detail: str
    status: int
    request_id: uuid.UUID
    instance: str


class ContentFieldError(ContractModel):
    loc: list[str | int]
    msg: str
    code: str


class ContentValidationProblem(ContentProblemDetails):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "examples": [
                {
                    "type": "urn:cms:error:validation-failed",
                    "title": "Ошибка валидации",
                    "detail": "Проверьте указанные поля.",
                    "status": 422,
                    "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "errors": [
                        {
                            "loc": ["body", "change_reason"],
                            "msg": "Укажите причину переноса срока.",
                            "code": "required",
                        }
                    ],
                }
            ]
        },
    )

    errors: Annotated[list[ContentFieldError], pydantic.Field(min_length=1)]


class InvalidTransitionProblem(ContentProblemDetails):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "examples": [
                {
                    "type": "urn:cms:error:invalid-transition",
                    "title": "Недопустимый переход",
                    "detail": "Действие недоступно в текущем статусе.",
                    "status": 409,
                    "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "current_status": "idea",
                    "action": "publish",
                    "allowed_transitions": ["start_work", "cancel"],
                }
            ]
        },
    )

    current_status: ContentStatus
    action: TransitionAction
    allowed_transitions: list[TransitionAction]


class PublishRequirementsProblem(ContentProblemDetails):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "examples": [
                {
                    "type": "urn:cms:error:publish-requirements-not-met",
                    "title": "Материал не готов к публикации",
                    "detail": "Добавьте ссылку на опубликованный материал.",
                    "status": 422,
                    "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "missing_fields": ["publication_url"],
                }
            ]
        },
    )

    missing_fields: list[str]


class RevisionMismatchProblem(ContentProblemDetails):
    model_config = pydantic.ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "type": "urn:cms:error:revision-mismatch",
                    "title": "Карточка изменилась",
                    "detail": "Прочитайте актуальную карточку и проверьте свои изменения.",
                    "status": 412,
                    "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "current_revision": 8,
                }
            ]
        },
    )

    current_revision: Revision


class EtagMismatchProblem(ContentProblemDetails):
    model_config = pydantic.ConfigDict(
        extra="forbid",
        populate_by_name=True,
        json_schema_extra={
            "examples": [
                {
                    "type": "urn:cms:error:etag-mismatch",
                    "title": "Гостевая подпись изменилась",
                    "detail": "Прочитайте актуальную версию и повторите изменение.",
                    "status": 412,
                    "request_id": "6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "instance": "urn:uuid:6d95652a-2a3c-4c53-b3f4-13b26ef92f18",
                    "current_etag": '"8"',
                }
            ]
        },
    )

    current_etag: str
