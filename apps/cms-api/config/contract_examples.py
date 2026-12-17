"""Примеры CMS Web для экспорта целевого OpenAPI."""

from datetime import date
from uuid import UUID

from dmr.openapi.objects import Example, MediaType, Operation, Response
from dmr.openapi.objects.paths import Paths

from apps.accounts.schemas import MeSchema, TelegramStartResponseSchema
from apps.content.schemas import Actor, ContentKind, ContentPage, ContentStatus, ContentSummary
from config.api_problems import CSRF, FORBIDDEN, UNAUTHORIZED, Problem, ProblemDetails

_JSON = "application/json"
_PROBLEM_JSON = "application/problem+json"
_REQUEST_ID = "6d95652a-2a3c-4c53-b3f4-13b26ef92f18"
_AUTHOR = MeSchema(
    uid=UUID("c0b94c38-1493-4284-9602-7aa4a48803b2"),
    name="Анна",
    role="author",
    is_active=True,
)


def _media_type(operation: Operation | None, status: str, content_type: str) -> MediaType:
    if operation is None or operation.responses is None:
        raise ValueError("Missing operation or responses for CMS Web example")
    response = operation.responses[status]
    if not isinstance(response, Response) or response.content is None:
        raise ValueError(f"{operation.operation_id}: expected an inline response with content for {status}")
    media_type = response.content[content_type]
    if not isinstance(media_type, MediaType):
        raise TypeError(f"{operation.operation_id}: expected an inline media type for {status} {content_type}")
    return media_type


def _problem_example(problem: Problem) -> Example:
    value = ProblemDetails(
        type=problem.code,
        title=problem.title,
        status=problem.status,
        detail=problem.detail,
        request_id=_REQUEST_ID,
        instance=f"urn:uuid:{_REQUEST_ID}",
    )
    return Example(value=value)


def add_cms_web_examples(paths: Paths) -> None:
    """Заполнить примеры существующих ответов для прототипа CMS Web."""
    contents = paths["/api/v1/contents/"].get
    items = [
        ContentSummary(
            id=UUID(identifier),
            slug=slug,
            title=title,
            kind=ContentKind.ARTICLE,
            status=ContentStatus.IDEA,
            rubric=None,
            responsible=Actor(id=_AUTHOR.uid, display_name=_AUTHOR.name),
            coauthors=[],
            guest_authors=[],
            planned_date=planned_date,
            publication_url=None,
            is_overdue=False,
            revision=1,
            published_at=None,
        )
        for identifier, slug, title, planned_date in (
            ("eb76e4c2-c8d4-4c1f-9d3f-e255931a68e2", "college-clubs", "Гид по студенческим клубам", date(2027, 3, 5)),
            ("a931c17c-0712-4c5c-bb43-f067a4cbee84", "volunteer-team", "Один день с волонтёрами", None),
        )
    ]
    populated = ContentPage(items=items, page=1, page_size=50, total=2, total_pages=1)
    empty = ContentPage(items=[], page=1, page_size=50, total=0, total_pages=0)
    _media_type(contents, "200", _JSON).examples = {
        "populated": Example(value=populated.model_dump(mode="json")),
        "empty": Example(value=empty.model_dump(mode="json")),
    }

    me = paths["/api/v1/auth/me/"].get
    profiles = [
        _AUTHOR,
        MeSchema(uid=UUID("d178fd87-6b3f-4d4a-9b58-b598d3267a17"), name="Елена", role="editor", is_active=True),
        MeSchema(uid=UUID("bb86d242-0ff4-46da-a29c-256c415d5290"), name="Алина", role="observer", is_active=True),
        MeSchema(uid=UUID("ea689700-b879-4daf-a4ab-0b982015a316"), name="Михаил", role="admin", is_active=True),
    ]
    _media_type(me, "200", _JSON).examples = {
        profile.role: Example(value=profile.model_dump(mode="json")) for profile in profiles
    }

    start = paths["/api/v1/auth/telegram/start/"].post
    login = TelegramStartResponseSchema(
        authorization_url="https://oauth.telegram.org/auth?client_id=123456&response_type=code",
    )
    _media_type(start, "200", _JSON).example = login.model_dump(mode="json")

    logout = paths["/api/v1/auth/logout/"].post
    for operation in (contents, me, logout):
        _media_type(operation, "401", _PROBLEM_JSON).examples = {"unauthorized": _problem_example(UNAUTHORIZED)}
    for operation in (contents, me):
        _media_type(operation, "403", _PROBLEM_JSON).examples = {"permissionDenied": _problem_example(FORBIDDEN)}
    for operation in (start, logout):
        _media_type(operation, "403", _PROBLEM_JSON).examples = {"csrfFailed": _problem_example(CSRF)}
