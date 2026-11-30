import asyncio
import json
import logging
from io import StringIO
from ipaddress import ip_address
from unittest.mock import patch
from uuid import UUID

import pytest
from django.apps import apps
from django.http import HttpResponseRedirect, JsonResponse
from django.test import AsyncClient, Client, RequestFactory, override_settings
from django.urls import path
from structlog.contextvars import bound_contextvars, get_contextvars

from config.http_logging import request_logging

CANARY = "private-canary-value"
INCOMING_V4 = "e8412371-ffff-47b9-b144-b970fe7160bd"
INCOMING_V7 = "01a20cb3-6c54-7682-a3e2-507d79733bdb"
TRUSTED_PROXY = "2001:db8::1"
CORRELATION_ID = "Astro_Render-4F7a"
TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = f"00-{TRACE_ID}-00f067aa0ba902b7-01"
IDENTIFIERS = {"request_id", "correlation_id", "trace_id"}


async def success(request):
    before = get_contextvars()
    await asyncio.sleep(0)
    assert before == get_contextvars()
    return JsonResponse({key: before[key] for key in IDENTIFIERS & before.keys()})


def redirect(request):
    return HttpResponseRedirect("/ok/")


def failure(request):
    raise RuntimeError(CANARY)


urlpatterns = [path("ok/", success), path("redirect/", redirect), path("error/", failure)]


@pytest.fixture
def stream():
    output = StringIO()
    handler = logging.getLogger("cms").handlers[0]
    with patch.object(handler, "stream", output):
        yield output


@override_settings(ROOT_URLCONF=__name__, DEBUG=False)
def test_responses(stream, capfd, caplog):
    client = Client(raise_request_exception=False)
    for url, code, outcome in [
        ("/ok/", 200, "success"),
        ("/redirect/", 302, "success"),
        (f"/{CANARY}/", 404, "client_error"),
        ("/error/", 500, "server_error"),
    ]:
        response = client.post(
            f"{url}?query={CANARY}",
            CANARY,
            content_type="text/plain",
            headers={"Authorization": CANARY, "X-Correlation-Id": CORRELATION_ID, "Traceparent": TRACEPARENT},
        )
        assert response.status_code == code
        event = json.loads(stream.getvalue())
        assert set(event) == {
            "event",
            "component",
            "operation",
            "outcome",
            "request_id",
            "correlation_id",
            "trace_id",
            "status_code",
            "elapsed_ms",
            "environment",
            "timestamp",
            "release",
        }
        assert event["event"] == "request_finished"
        assert event["component"] == "cms-api"
        assert event["operation"] == "http_request"
        assert event["outcome"] == outcome
        assert event["status_code"] == code
        assert event["elapsed_ms"] >= 0
        assert event["timestamp"].endswith("Z")
        assert event["request_id"] == response["X-Request-Id"]
        assert UUID(event["request_id"]).version == 7
        assert event["correlation_id"] == response["X-Correlation-Id"] == CORRELATION_ID
        assert event["trace_id"] == TRACE_ID
        assert "Traceparent" not in response.headers
        assert "Trace-Id" not in response.headers
        assert CANARY not in stream.getvalue()
        stream.seek(0)
        stream.truncate()
    captured = capfd.readouterr()
    assert CANARY not in captured.out + captured.err + caplog.text


@pytest.mark.parametrize(
    ("proxy", "peer", "incoming", "accepted"),
    [
        (None, TRUSTED_PROXY, INCOMING_V7, False),
        (TRUSTED_PROXY, "2001:db8::2", INCOMING_V7, False),
        (TRUSTED_PROXY, "unknown", INCOMING_V7, False),
        (TRUSTED_PROXY, "2001:db8:0:0:0:0:0:1", INCOMING_V4, True),
        (TRUSTED_PROXY, TRUSTED_PROXY, INCOMING_V7.upper(), True),
        (TRUSTED_PROXY, TRUSTED_PROXY, "12345678-1234-1234-8234-123456789012", False),
        (TRUSTED_PROXY, TRUSTED_PROXY, "12345678-1234-7234-0234-123456789012", False),
        (TRUSTED_PROXY, TRUSTED_PROXY, f"{INCOMING_V7},{INCOMING_V4}", False),
        (TRUSTED_PROXY, TRUSTED_PROXY, None, False),
    ],
)
@override_settings(ROOT_URLCONF=__name__)
def test_trust_request_id(stream, proxy, peer, incoming, accepted):
    headers = {"X-Forwarded-For": TRUSTED_PROXY}
    if incoming is not None:
        headers["X-Request-Id"] = incoming

    recorder = apps.get_app_config("core").request_log
    with patch.object(recorder, "trusted_proxy_ip", ip_address(proxy) if proxy else None):
        response = Client().get("/ok/", headers=headers, REMOTE_ADDR=peer)

    request_id = response["X-Request-Id"]
    assert response.json() == {"request_id": request_id}
    assert json.loads(stream.getvalue())["request_id"] == request_id
    if accepted:
        assert request_id == incoming.lower()
    else:
        assert UUID(request_id).version == 7
        assert request_id != incoming


@pytest.mark.parametrize(
    ("value", "accepted"),
    [
        (None, False),
        ("aB1_-Cd2", True),
        ("a" * 64, True),
        ("a" * 7, False),
        ("a" * 65, False),
        (f"!{CANARY}", False),
        (f" {CORRELATION_ID}", False),
        (f"{CORRELATION_ID},{CORRELATION_ID}", False),
    ],
)
@override_settings(ROOT_URLCONF=__name__)
def test_correlation_id_validation(stream, value, accepted):
    headers = {} if value is None else {"x-correlation-id": value}
    response = Client().get("/ok/", headers=headers)

    assert response.status_code == 200
    event = json.loads(stream.getvalue())
    if accepted:
        assert event["correlation_id"] == response["X-Correlation-Id"] == value
    else:
        assert "correlation_id" not in event
        assert "X-Correlation-Id" not in response.headers
    assert CANARY not in stream.getvalue()


@pytest.mark.parametrize(
    "value",
    [
        None,
        TRACEPARENT,
        TRACEPARENT.replace(TRACE_ID, "0" * 32),
        TRACEPARENT.replace("00f067aa0ba902b7", "0" * 16),
        TRACEPARENT.replace(TRACE_ID, TRACE_ID[:-1]),
        TRACEPARENT.upper(),
        f"{TRACEPARENT}-00",
        f"01{TRACEPARENT[2:]}",
        f"{TRACEPARENT},{TRACEPARENT}",
    ],
)
@override_settings(ROOT_URLCONF=__name__)
def test_traceparent_validation(stream, value):
    headers = {} if value is None else {"traceparent": value}
    response = Client().get("/ok/", headers=headers)

    assert response.status_code == 200
    event = json.loads(stream.getvalue())
    context = response.json()
    if value == TRACEPARENT:
        assert event["trace_id"] == context["trace_id"] == TRACE_ID
    else:
        assert "trace_id" not in event
        assert "trace_id" not in context
    assert "Traceparent" not in response.headers
    assert TRACEPARENT not in stream.getvalue()


@override_settings(ROOT_URLCONF=__name__)
def test_concurrent_requests(stream):
    async def run():
        client = AsyncClient()
        responses = await asyncio.gather(
            client.get("/ok/", headers={"X-Correlation-Id": CORRELATION_ID}),
            client.get("/ok/", headers={"traceparent": TRACEPARENT}),
            client.get("/ok/", headers={"X-Correlation-Id": CORRELATION_ID}),
            client.get("/ok/"),
        )
        assert not IDENTIFIERS & get_contextvars().keys()
        return responses

    responses = asyncio.run(run())
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert len(events) == len(responses)
    assert len({response["X-Request-Id"] for response in responses}) == len(responses)
    contexts = {event["request_id"]: {key: event[key] for key in IDENTIFIERS & event.keys()} for event in events}
    for response, optional in zip(
        responses,
        [{"correlation_id": CORRELATION_ID}, {"trace_id": TRACE_ID}, {"correlation_id": CORRELATION_ID}, {}],
        strict=True,
    ):
        request_id = response["X-Request-Id"]
        assert contexts[request_id] == response.json() == {"request_id": request_id, **optional}
        assert response.headers.get("X-Correlation-Id") == optional.get("correlation_id")


def test_cancelled_request_restores_context(stream):
    async def run():
        async def cancel(request):
            context = get_contextvars()
            assert UUID(context["request_id"]).version == 7
            assert context["trace_id"] == TRACE_ID
            assert context["unrelated"] == "keep"
            assert "correlation_id" not in context
            asyncio.current_task().cancel()
            await asyncio.sleep(0)

        middleware = request_logging(cancel)
        request = RequestFactory().get("/ok/", headers={"traceparent": TRACEPARENT})
        with bound_contextvars(request_id="existing", correlation_id="original", trace_id="old", unrelated="keep"):
            before = get_contextvars()
            with pytest.raises(asyncio.CancelledError):
                await middleware(request)
            assert get_contextvars() == before

    asyncio.run(run())
    assert stream.getvalue() == ""


def test_exception_restores_context_in_both_dispatch_modes(stream):
    request = RequestFactory().get("/api/v1/fail/", headers={"X-Correlation-Id": CORRELATION_ID})

    def fail(request):
        assert get_contextvars()["correlation_id"] == CORRELATION_ID
        raise RuntimeError(CANARY)

    async def fail_async(request):
        fail(request)

    with bound_contextvars(request_id="outer", trace_id="old"):
        before = get_contextvars()
        with pytest.raises(RuntimeError, match=CANARY):
            request_logging(fail)(request)
        assert get_contextvars() == before

        async def verify():
            with pytest.raises(RuntimeError, match=CANARY):
                await request_logging(fail_async)(request)
            assert get_contextvars() == before

        asyncio.run(verify())
    assert stream.getvalue() == ""
