import asyncio
import json
import logging
import os
from io import StringIO
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from asgiref.sync import ThreadSensitiveContext, sync_to_async
from django.apps import apps
from django.conf import settings
from django.db import OperationalError, connections
from django.test import AsyncClient, Client, override_settings
from django.urls import path
from pydantic import SecretStr
from sentry_sdk.transport import Transport

from apps.core.health.adapters import DatabaseProbe
from config.api_controller import ApiController
from config.error_reporting import configure_error_reporting
from config.runtime import get_settings
from config.urls import urlpatterns as cms_urls

PRIVATE = "private-tracker-canary"
DSN = "https://dummy-public-key@example.invalid/1"
RELEASE = "cms-test-release"


class MemoryTransport(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.events = []

    def capture_envelope(self, envelope):
        self.events.append(envelope.get_event())


class FailingTransport(MemoryTransport):
    def capture_envelope(self, envelope):
        super().capture_envelope(envelope)
        raise RuntimeError(PRIVATE)


def crash(request):
    raise RuntimeError(f"SQL includes {PRIVATE}")


def crash_middleware(get_response):
    def middleware(request):
        if request.path == "/api/v1/crash-middleware/":
            crash(request)
        return get_response(request)

    return middleware


class SyncCrash(ApiController):
    def get(self) -> int:
        crash(self.request)
        return 0


class AsyncCrash(ApiController):
    async def get(self) -> int:
        await asyncio.sleep(0)
        crash(self.request)
        return 0


class BadResponse(ApiController):
    def get(self) -> int:
        return cast("int", PRIVATE)


urlpatterns = [
    path("api/v1/crash-view/", crash),
    path("api/v1/crash-sync/", SyncCrash.as_view()),
    path("api/v1/crash-async/", AsyncCrash.as_view()),
    path("api/v1/bad-output/", BadResponse.as_view()),
    *cms_urls,
]


@pytest.fixture(autouse=True)
def test_urlconf():
    middleware = [*settings.MIDDLEWARE, f"{__name__}.crash_middleware"]
    with override_settings(ROOT_URLCONF=__name__, DEBUG=False, MIDDLEWARE=middleware):
        yield


@pytest.fixture
def recording(monkeypatch):
    transport = MemoryTransport()
    tracker = configure_error_reporting(
        get_settings().model_copy(
            update={
                "sentry_dsn": SecretStr(DSN),
                "release": RELEASE,
            }
        )
    )
    tracker.transport = transport
    monkeypatch.setattr(apps.get_app_config("core").request_log, "error_client", tracker)
    with StringIO() as stream, patch.object(logging.getLogger("cms").handlers[0], "stream", stream):
        yield transport, stream


@pytest.mark.parametrize("source", ["crash-sync", "crash-async", "crash-view", "crash-middleware", "bad-output"])
def test_unexpected_failure_reaches_tracker_once(recording, source):
    transport, stream = recording
    client = Client(raise_request_exception=False)
    client.cookies["probe"] = PRIVATE
    method = "POST" if source in {"crash-view", "crash-middleware"} else "GET"
    response = client.generic(
        method,
        f"/api/v1/{source}/?probe={PRIVATE}",
        PRIVATE if method == "POST" else "",
        headers={"Authorization": PRIVATE},
    )
    assert response.status_code == 500
    (event,) = transport.events
    log = json.loads(stream.getvalue())
    assert log["event"] == "request_finished" and log["status_code"] == 500
    assert response.json()["request_id"] == response["X-Request-Id"] == log["request_id"] == event["tags"]["request_id"]
    assert event["release"] == RELEASE and event["environment"] == get_settings().environment
    assert set(event) == {"event_id", "timestamp", "platform", "level", "release", "environment", "tags", "exception"}
    (error,) = event["exception"]["values"]
    assert set(error) == {"type", "module", "stacktrace"}
    assert error["stacktrace"]["frames"]
    assert all(set(frame) == {"module", "function", "lineno"} for frame in error["stacktrace"]["frames"])
    assert PRIVATE not in json.dumps(event) + stream.getvalue() + response.content.decode()


def test_expected_errors_and_readiness_are_not_reported(recording, monkeypatch):
    def database_unavailable(self):
        raise OperationalError(PRIVATE)

    monkeypatch.setattr(DatabaseProbe, "_ping", database_unavailable)
    transport, stream = recording
    client = Client()
    responses = [
        client.get("/api/v1/absent/"),
        client.post("/api/v1/users/", {}, content_type="application/json"),
        client.get("/readyz"),
    ]
    assert [response.status_code for response in responses] == [404, 422, 503]
    assert not transport.events
    assert len(stream.getvalue().splitlines()) == len(responses)


def test_concurrent_requests_keep_their_event_ids(recording):
    async def run():
        client = AsyncClient()
        return await asyncio.gather(*[client.get("/api/v1/crash-async/") for _ in range(3)])

    transport, stream = recording
    responses = asyncio.run(run())
    ids = {response.json()["request_id"] for response in responses}
    assert len(ids) == len(transport.events) == len(responses)
    assert {event["tags"]["request_id"] for event in transport.events} == ids
    assert {json.loads(line)["request_id"] for line in stream.getvalue().splitlines()} == ids


def test_transport_failure_preserves_response_and_log(recording):
    _, stream = recording
    tracker = apps.get_app_config("core").request_log.error_client
    tracker.transport = transport = FailingTransport()
    response = Client().get("/api/v1/crash-sync/")
    assert response.status_code == 500
    (event,) = transport.events
    assert response["X-Request-Id"] == event["tags"]["request_id"] == json.loads(stream.getvalue())["request_id"]
    assert PRIVATE not in stream.getvalue()


def test_empty_dsn_disables_reporting():
    assert configure_error_reporting(get_settings().model_copy(update={"sentry_dsn": SecretStr("")})) is None


@pytest.mark.skipif(not os.getenv("CMS_GLITCHTIP_SMOKE_DSN"), reason="Передайте DSN изолированного GlitchTip")
@pytest.mark.django_db(transaction=True)
def test_glitchtip_smoke(monkeypatch):
    app_settings = get_settings().model_copy(
        update={
            "sentry_dsn": SecretStr(os.environ["CMS_GLITCHTIP_SMOKE_DSN"]),
            "release": os.environ["RELEASE"],
        }
    )
    tracker = configure_error_reporting(app_settings)
    monkeypatch.setattr(apps.get_app_config("core").request_log, "error_client", tracker)

    async def run():
        async with ThreadSensitiveContext():
            try:
                client = AsyncClient()
                for _ in range(2):
                    response = await client.get(
                        f"/api/v1/crash-sync/?probe={PRIVATE}", headers={"Authorization": PRIVATE}
                    )
                    assert response.status_code == 500
                    print(response["X-Request-Id"])
                assert (await client.get("/healthz")).status_code == 200
                assert (await client.get("/readyz")).status_code == 200
            finally:
                await sync_to_async(connections.close_all)()

    log = StringIO()
    try:
        with patch.object(logging.getLogger("cms").handlers[0], "stream", log):
            asyncio.run(run())
    finally:
        tracker.close(timeout=5)
    output = log.getvalue()
    assert PRIVATE not in output
    with Path(os.environ["CMS_GLITCHTIP_SMOKE_LOG"]).open("a", encoding="utf-8") as file:
        file.write(output)
