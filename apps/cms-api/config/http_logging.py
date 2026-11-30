import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http import HTTPStatus
from inspect import iscoroutinefunction
from ipaddress import IPv4Address, IPv6Address, ip_address
from time import perf_counter
from typing import TYPE_CHECKING, cast
from uuid import uuid7

from django.apps import apps
from django.http import HttpRequest, HttpResponse
from django.utils.decorators import sync_and_async_middleware
from sentry_sdk import Client
from structlog.contextvars import bind_contextvars, get_contextvars, reset_contextvars, unbind_contextvars
from structlog.stdlib import BoundLogger

from config.api_problems import CSRF, ProblemResponse
from config.error_reporting import report_request_failure

if TYPE_CHECKING:
    from apps.core.apps import CoreConfig


REQUEST_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[47][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.IGNORECASE)
CORRELATION_ID_RE = re.compile(r"[a-zA-Z0-9_-]{8,64}")
TRACEPARENT_RE = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}")


def _trace_id(traceparent: str) -> str | None:
    match = TRACEPARENT_RE.fullmatch(traceparent)
    if match is None:
        return None
    trace_id, parent_id = match.groups()
    if trace_id == "0" * 32 or parent_id == "0" * 16:
        return None
    return trace_id


class RequestLog:
    """Record an HTTP completion using the process logger and request-local context."""

    def __init__(
        self,
        logger: BoundLogger,
        trusted_proxy_ip: IPv4Address | IPv6Address | None = None,
        *,
        error_client: Client | None = None,
    ) -> None:
        self.logger = logger
        self.error_client = error_client
        self.trusted_proxy_ip = trusted_proxy_ip

    def _trusted_request_id(self, request: HttpRequest) -> str | None:
        value = request.headers.get("X-Request-Id", "")
        if self.trusted_proxy_ip is None or REQUEST_ID_RE.fullmatch(value) is None:
            return None
        try:
            peer = ip_address(request.META.get("REMOTE_ADDR", ""))
        except ValueError:
            return None
        return value.lower() if peer == self.trusted_proxy_ip else None

    @contextmanager
    def start(self, request: HttpRequest) -> Iterator[float]:
        """Scope the identifiers to this request, including its completion event."""
        request_id = self._trusted_request_id(request) or str(uuid7())
        correlation = request.headers.get("X-Correlation-Id", "")
        correlation_id = correlation if CORRELATION_ID_RE.fullmatch(correlation) else None
        trace_id = _trace_id(request.headers.get("traceparent", ""))
        tokens = bind_contextvars(request_id=request_id, correlation_id=correlation_id, trace_id=trace_id)
        try:
            if correlation_id is None:
                unbind_contextvars("correlation_id")
            if trace_id is None:
                unbind_contextvars("trace_id")
            yield perf_counter()
        finally:
            reset_contextvars(**tokens)

    def finish(self, request: HttpRequest, response: HttpResponse, started: float) -> HttpResponse:
        """Set the response identifiers and record the completion event."""
        status = response.status_code
        if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
            outcome = "server_error"
        elif status >= HTTPStatus.BAD_REQUEST:
            outcome = "client_error"
        else:
            outcome = "success"
        context = get_contextvars()
        response["X-Request-Id"] = context["request_id"]
        correlation_id = context.get("correlation_id")
        if correlation_id is None:
            del response["X-Correlation-Id"]
        else:
            response["X-Correlation-Id"] = correlation_id
        fields = {}
        level = logging.INFO
        if isinstance(response, ProblemResponse):
            level = response.problem.level
            fields["problem_type"] = response.problem.code
            fields["level"] = logging.getLevelName(level)
            if response.error_frames:
                fields["error_frames"] = response.error_frames
            if response.problem == CSRF:
                fields["security_event"] = True
        self.logger.bind(**fields).log(
            level,
            "request_finished",
            operation="http_request",
            outcome=outcome,
            status_code=status,
            elapsed_ms=round((perf_counter() - started) * 1000, 3),
        )
        if status == HTTPStatus.INTERNAL_SERVER_ERROR and self.error_client is not None:
            report_request_failure(self.error_client, request, context["request_id"])
        return response


@sync_and_async_middleware
def request_logging(get_response: Callable) -> Callable:
    recorder = cast("CoreConfig", apps.get_app_config("core")).request_log
    if iscoroutinefunction(get_response):

        async def async_middleware(request: HttpRequest) -> HttpResponse:
            with recorder.start(request) as started:
                return recorder.finish(request, await get_response(request), started)

        return async_middleware

    def middleware(request: HttpRequest) -> HttpResponse:
        with recorder.start(request) as started:
            return recorder.finish(request, get_response(request), started)

    return middleware
