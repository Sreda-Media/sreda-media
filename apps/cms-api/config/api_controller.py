from http import HTTPStatus
from typing import Any, override

from django.http import HttpResponse
from dmr import Controller, HeaderSpec, ResponseSpec
from dmr.endpoint import Endpoint
from dmr.errors import ErrorType
from dmr.metadata import EndpointMetadata
from dmr.openapi import OpenAPIContext
from dmr.openapi.objects import Header, Response, Schema
from dmr.openapi.objects.enums import OpenAPIType
from dmr.plugins.pydantic import PydanticFastSerializer
from dmr.problem_details import ProblemDetailsError
from dmr.serializer import BaseSerializer

from config.api_problems import ProblemDetails, ValidationProblemDetails, endpoint_error
from config.error_reporting import remember_exception


class ProblemSpec(ResponseSpec):
    @override
    def get_schema(
        self, metadata: EndpointMetadata, controller_cls: type[Controller[BaseSerializer]], context: OpenAPIContext
    ) -> Response:
        response = super().get_schema(metadata, controller_cls, context)
        if response.content:
            response.content = {ProblemDetailsError.content_type: response.content["application/json"]}
        response.headers = {
            **(response.headers or {}),
            "X-Request-Id": Header(required=True, schema=Schema(type=OpenAPIType.STRING, format="uuid")),
            "X-Correlation-Id": Header(schema=Schema(type=OpenAPIType.STRING, pattern=r"^[a-zA-Z0-9_-]{8,64}$")),
        }
        if self.status_code == HTTPStatus.METHOD_NOT_ALLOWED:
            response.headers["Allow"] = Header(required=True, schema=Schema(type=OpenAPIType.STRING))
        return response


def problem_spec(
    status: HTTPStatus,
    model: type[ProblemDetails] | None = None,
    *,
    headers: dict[str, HeaderSpec] | None = None,
) -> ProblemSpec:
    if model is None:
        model = ValidationProblemDetails if status == HTTPStatus.UNPROCESSABLE_ENTITY else ProblemDetails
    return ProblemSpec(model, status_code=status, headers=headers)


#: DMR throttle кладёт в 429 Retry-After и X-RateLimit-*; они должны быть
#: описаны в ResponseSpec, иначе validate_responses завернёт ответ как 500.
_THROTTLE_HEADERS = {
    name: HeaderSpec(required=False)
    for name in ("Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")
}

COMMON_PROBLEMS = (
    *(
        problem_spec(status)
        for status in (
            HTTPStatus.BAD_REQUEST,
            HTTPStatus.UNAUTHORIZED,
            HTTPStatus.FORBIDDEN,
            HTTPStatus.NOT_FOUND,
            HTTPStatus.METHOD_NOT_ALLOWED,
            HTTPStatus.NOT_ACCEPTABLE,
            HTTPStatus.UNPROCESSABLE_ENTITY,
            HTTPStatus.GONE,
            HTTPStatus.SERVICE_UNAVAILABLE,
            HTTPStatus.INTERNAL_SERVER_ERROR,
        )
    ),
    problem_spec(HTTPStatus.TOO_MANY_REQUESTS, headers=_THROTTLE_HEADERS),
)


class ApiController(Controller[PydanticFastSerializer]):
    """Common error contract for versioned API endpoints."""

    is_abstract = True
    error_model = ProblemDetails
    responses = COMMON_PROBLEMS

    @override
    def format_error(
        self,
        error: str | Exception,
        *,
        loc: str | list[str | int] | None = None,
        error_type: str | ErrorType | None = None,
    ) -> Any:
        # DMR sends response-validation failures directly here, outside handle_error.
        if isinstance(error, Exception):
            remember_exception(self.request, error)
            error = "Ошибка формирования ответа."
        return super().format_error(error, loc=loc, error_type=error_type)

    @override
    def handle_error(
        self, endpoint: Endpoint, controller: Controller[PydanticFastSerializer], exc: Exception
    ) -> HttpResponse:
        return _with_provider_headers(endpoint_error(self.request, exc), exc)

    @override
    async def handle_async_error(
        self, endpoint: Endpoint, controller: Controller[PydanticFastSerializer], exc: Exception
    ) -> HttpResponse:
        return _with_provider_headers(endpoint_error(self.request, exc), exc)


def _with_provider_headers(response: HttpResponse, exc: Exception) -> HttpResponse:
    """Сохранить Retry-After / X-RateLimit-* от DMR throttling в problem-ответе."""
    for name, value in (getattr(exc, "headers", None) or {}).items():
        response[name] = value
    return response
