import sys
from contextlib import suppress
from traceback import walk_tb
from typing import cast

from django.http import HttpRequest
from sentry_sdk import Client
from sentry_sdk.types import Event, Hint

from config.runtime import AppSettings

_REQUEST_EXCEPTION = "cms.exception"
_FRAME_FIELDS = ("module", "function", "lineno")
_EVENT_FIELDS = ("event_id", "timestamp", "platform", "level", "release", "environment")


def remember_exception(request: HttpRequest, exc: BaseException) -> None:
    frames = []
    log_frames = []
    for frame, line in walk_tb(exc.__traceback__):
        function = frame.f_code.co_qualname
        frames.append({"module": frame.f_globals.get("__name__", ""), "function": function, "lineno": line})
        log_frames.append(f"{function}:{line}")
    request.META[_REQUEST_EXCEPTION] = {
        "type": type(exc).__qualname__,
        "module": type(exc).__module__,
        "stacktrace": {"frames": frames},
    }
    request.META["cms.error_frames"] = log_frames


def remember_django_exception(sender: object, request: HttpRequest, **kwargs: object) -> None:
    if (exc := sys.exception()) is not None:
        remember_exception(request, exc)


def _allowed_event(event: Event, _hint: Hint) -> Event | None:
    # Rebuild the envelope payload after SDK enrichment, including nested exception data.
    exceptions = (event.get("exception") or {}).get("values") or []
    tags = event.get("tags") or {}
    if len(exceptions) != 1 or "request_id" not in tags:
        return None
    exception = exceptions[0]
    frames = (exception.get("stacktrace") or {}).get("frames") or []
    payload = {
        **{key: event.get(key) for key in _EVENT_FIELDS if key in event},
        "tags": {"component": "cms-api", "request_id": tags["request_id"]},
        "exception": {
            "values": [
                {
                    "type": exception["type"],
                    "module": exception["module"],
                    "stacktrace": {"frames": [{key: frame[key] for key in _FRAME_FIELDS} for frame in frames]},
                },
            ],
        },
    }
    return cast("Event", payload)


def configure_error_reporting(settings: AppSettings) -> Client | None:
    dsn = settings.sentry_dsn.get_secret_value()
    if not dsn:
        return None
    # Use a dedicated client so SDK integrations do not patch Django, logging or global scope.
    return Client(
        dsn=dsn,
        environment=settings.environment,
        release=settings.release or "local",
        default_integrations=False,
        auto_enabling_integrations=False,
        debug=False,
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "database_query_data": False,
            "stack_frame_variables": False,
            "frame_context_lines": 0,
        },
        max_breadcrumbs=0,
        traces_sample_rate=0.0,
        profiles_sample_rate=0.0,
        enable_logs=False,
        auto_session_tracking=False,
        send_client_reports=False,
        transport_queue_size=100,
        shutdown_timeout=2,
        before_send=_allowed_event,
    )


def report_request_failure(client: Client, request: HttpRequest, request_id: str) -> None:
    exception = request.META.pop(_REQUEST_EXCEPTION, None)
    if exception is None:
        return
    # A failure to queue telemetry must not replace the response or expose SDK errors.
    with suppress(Exception):
        client.capture_event(
            {
                "level": "error",
                "platform": "python",
                "tags": {"request_id": request_id},
                "exception": {"values": [exception]},
            }
        )
