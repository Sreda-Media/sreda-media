import json
import logging
from enum import StrEnum
from http import HTTPStatus
from io import StringIO
from typing import cast
from unittest.mock import patch

import pydantic
import pytest
from django.db import IntegrityError
from django.http import HttpResponse
from django.test import Client, override_settings
from django.urls import path
from django.views.decorators.csrf import csrf_protect
from dmr import Body, modify
from dmr.openapi import OpenAPIConfig, build_schema
from dmr.routing import Router
from dmr.routing import path as api_path
from structlog.contextvars import get_contextvars

from apps.accounts.services import LoginService
from apps.core.exceptions import DomainError
from apps.users.models import CustomUser
from config.api_controller import ApiController, problem_spec
from config.api_problems import Problem, ProblemDetails, ProblemExtensions, map_error
from config.urls import api_v1_router

USERS = "/api/v1/users/"
PROBE = "/api/v1/probe/"
START = "/api/v1/auth/telegram/start/"
PRIVATE = "private-validation-canary"
MEDIA = "application/problem+json"


@csrf_protect
def protected(request):
    return HttpResponse()


def broken(request):
    raise RuntimeError(PRIVATE)


class BrokenController(ApiController):
    def get(self) -> int:
        return cast("int", PRIVATE)


class WorkflowCode(StrEnum):
    INVALID_TRANSITION = "urn:cms:error:invalid-transition"


class InvalidTransitionError(DomainError):
    def __init__(self, current_status: str, action: str):
        self.current_status = current_status
        self.action = action


class TransitionFields(ProblemExtensions):
    current_status: str
    action: str


class TransitionDetails(ProblemDetails):
    current_status: str
    action: str


@map_error.register
def _transition_problem(exc: InvalidTransitionError) -> Problem:
    return Problem(
        WorkflowCode.INVALID_TRANSITION,
        HTTPStatus.CONFLICT,
        "Переход запрещён",
        "Проверьте статус статьи.",
        logging.WARNING,
        extensions=TransitionFields(current_status=exc.current_status, action=exc.action),
    )


class TransitionController(ApiController):
    @modify(extra_responses=[problem_spec(HTTPStatus.CONFLICT, TransitionDetails)])
    def post(self) -> int:
        raise InvalidTransitionError("draft", "publish")


class ProbeSchema(pydantic.BaseModel):
    """Тело-проба для проверки формы 422; парольные flow закрыты в 0.2."""

    username: str
    password: str


class ProbeController(ApiController):
    """Тестовый контроллер контракта общих ошибок, не часть продуктового API."""

    def get(self) -> str:
        """Пробный GET."""
        return "ok"

    def post(self, parsed_body: Body[ProbeSchema]) -> ProbeSchema:
        """Пробный POST с обязательными полями."""
        return parsed_body


workflow_router = Router(
    "api/v1/",
    [
        api_path("workflow/", TransitionController.as_view(), name="workflow"),
        api_path("probe/", ProbeController.as_view(), name="probe"),
    ],
)


urlpatterns = [
    api_v1_router.to_urlpatterns(namespace="api-v1"),
    workflow_router.to_urlpatterns(namespace="test-workflow"),
    path("api/v1/invalid-output/", BrokenController.as_view()),
    path("api/v1/protected/", protected),
    path("api/v1/broken/", broken),
]


def assert_problem(response, status, slug, extra_fields=()):
    assert response.status_code == status
    assert response["Content-Type"] == MEDIA
    body = response.json()
    assert body["type"] == f"urn:cms:error:{slug}"
    assert body["status"] == status
    assert body["request_id"] == response["X-Request-Id"]
    assert body["instance"] == f"urn:uuid:{body['request_id']}"
    assert isinstance(body["detail"], str) and body["detail"] and body["title"]
    assert body.keys() == {"type", "title", "status", "detail", "instance", "request_id"} | (
        {"errors"} if status == 422 else set(extra_fields)
    )
    assert PRIVATE not in response.content.decode()


@override_settings(ROOT_URLCONF=__name__)
@pytest.mark.parametrize(
    ("request_parts", "expected"),
    [
        (("POST", PROBE, "{", "application/json"), (400, "malformed-request", "INFO")),
        (("POST", PROBE, "{}", "*/*"), (422, "validation-failed", "INFO")),
        (
            ("PATCH", USERS + "1/", '{"role":"superroot"}', "application/json"),
            (401, "unauthorized", "WARNING"),
        ),
        (("DELETE", PROBE, "", "*/*"), (405, "method-not-allowed", "INFO")),
        (("GET", PROBE, "", "text/html"), (406, "not-acceptable", "INFO")),
        (("GET", "/api/v1/absent/", "", "text/html"), (404, "not-found", "INFO")),
    ],
)
def test_http_contract(client, request_parts, expected):
    method, url, data, accept = request_parts
    status, slug, level = expected
    stream = StringIO()
    with patch.object(logging.getLogger("cms").handlers[0], "stream", stream):
        response = client.generic(
            method,
            url,
            data,
            content_type="application/json",
            headers={"Accept": accept, "X-Correlation-Id": "Render_42"},
        )
    assert_problem(response, status, slug)
    event = json.loads(stream.getvalue())
    assert event["problem_type"] == response.json()["type"]
    assert event["request_id"] == response["X-Request-Id"]
    assert event["level"] == level
    assert event["correlation_id"] == response["X-Correlation-Id"] == "Render_42"
    assert "request_id" not in get_contextvars()
    if status == 422:
        assert response.json()["errors"] == [
            {"loc": ["body", field], "msg": "Обязательное поле.", "code": "required"}
            for field in ("username", "password")
        ]
    if status == 405:
        assert set(response["Allow"].split(", ")) == {"GET", "POST"}


@override_settings(ROOT_URLCONF=__name__, DEBUG=False)
def test_csrf_and_unhandled_failure():
    client = Client(enforce_csrf_checks=True, raise_request_exception=False)
    stream = StringIO()
    with patch.object(logging.getLogger("cms").handlers[0], "stream", stream):
        csrf = client.post("/api/v1/protected/")
        failure = client.get("/api/v1/broken/")
    assert_problem(csrf, 403, "csrf-failed")
    assert_problem(failure, 500, "internal-error")
    warning, error = map(json.loads, stream.getvalue().splitlines())
    assert warning["request_id"] == csrf["X-Request-Id"]
    assert error["request_id"] == failure["X-Request-Id"]
    assert warning["security_event"] is True and warning["level"] == "WARNING"
    assert error["level"] == "ERROR"
    assert error["problem_type"] == failure.json()["type"]
    assert all(word not in failure.content.decode() for word in ("RuntimeError", "Traceback", PRIVATE))
    assert any(frame.startswith("broken:") for frame in error["error_frames"])
    assert PRIVATE not in stream.getvalue()


@override_settings(ROOT_URLCONF=__name__, DEBUG=False)
def test_response_validation_failure(client):
    stream = StringIO()
    with patch.object(logging.getLogger("cms").handlers[0], "stream", stream):
        response = client.get("/api/v1/invalid-output/")
    assert_failure_log(stream, response)
    assert PRIVATE not in stream.getvalue()
    assert_problem(response, 500, "internal-error")


@override_settings(DEBUG=False)
@pytest.mark.parametrize("exception_type", [IntegrityError, RuntimeError])
def test_unhandled_endpoint_exception(client, exception_type):
    """Непредвиденная ошибка anonymous use case не раскрывает детали и уходит в отчёт."""
    stream = StringIO()
    with (
        patch.object(logging.getLogger("cms").handlers[0], "stream", stream),
        patch.object(LoginService, "begin", side_effect=exception_type(PRIVATE)),
    ):
        response = client.post(START, {}, content_type="application/json")
    assert_problem(response, 500, "internal-error")
    assert_failure_log(stream, response)


def test_admin_csrf_preserves_html_response():
    response = Client(enforce_csrf_checks=True).post("/admin/login/")
    assert response.status_code == 403
    assert response["Content-Type"].startswith("text/html")


@pytest.mark.django_db
def test_admin_cannot_assign_unknown_role(client):
    admin = CustomUser.objects.create_user(username="admin", role=CustomUser.Role.ADMIN)
    target = CustomUser.objects.create_user(username="author", role=CustomUser.Role.AUTHOR)
    client.force_login(admin)
    response = client.patch(f"{USERS}{target.pk}/", {"role": "superroot"}, content_type="application/json")
    assert_problem(response, 403, "role-assignment-forbidden")
    target.refresh_from_db()
    assert target.role == CustomUser.Role.AUTHOR


@pytest.mark.django_db
def test_users_permissions_and_csrf():
    client = Client(enforce_csrf_checks=True)
    admin = CustomUser.objects.create_user(username="admin", role=CustomUser.Role.ADMIN)
    target = CustomUser.objects.create_user(username="author", role=CustomUser.Role.AUTHOR)
    detail = f"{USERS}{target.pk}/"
    for url in (USERS, detail):
        assert_problem(client.get(url), 401, "unauthorized")
    client.force_login(target)
    for url in (USERS, detail):
        assert client.get(url).status_code == 403
    target.is_active = False
    target.save(update_fields=["is_active"])
    for url in (USERS, detail):
        assert client.get(url).status_code == 403

    client.force_login(admin)
    for url in (USERS, detail):
        assert client.get(url).status_code == 200
    payload = {"role": CustomUser.Role.OBSERVER}
    assert client.patch(detail, payload, content_type="application/json").status_code == 403
    target.refresh_from_db()
    assert target.role == CustomUser.Role.AUTHOR
    assert client.get("/api/v1/auth/csrf/").status_code == 204
    headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
    response = client.patch(detail, payload, content_type="application/json", headers=headers)
    assert response.status_code == 200
    assert response.json()["role"] == CustomUser.Role.OBSERVER
    missing = f"{USERS}{target.pk + 1000}/"
    assert_problem(client.patch(missing, payload, content_type="application/json", headers=headers), 404, "not-found")


def assert_failure_log(stream, response):
    event = json.loads(stream.getvalue())
    assert event["event"] == "request_finished"
    assert event["level"] == "ERROR" and event["error_frames"]
    assert event["request_id"] == response["X-Request-Id"]
    assert event["problem_type"] == response.json()["type"]
    assert PRIVATE not in stream.getvalue()
    assert all(word not in response.content.decode() for word in ("RuntimeError", "Traceback", PRIVATE))


@override_settings(ROOT_URLCONF=__name__, DEBUG=False)
def test_typed_transition_conflict(client):
    stream = StringIO()
    with patch.object(logging.getLogger("cms").handlers[0], "stream", stream):
        response = client.post("/api/v1/workflow/")
    assert_problem(response, 409, "invalid-transition", ("current_status", "action"))
    body = response.json()
    assert (body["current_status"], body["action"]) == ("draft", "publish")
    event = json.loads(stream.getvalue())
    assert (event["event"], event["level"], event["problem_type"], event["request_id"]) == (
        "request_finished",
        "WARNING",
        body["type"],
        body["request_id"],
    )
    document = build_schema(workflow_router, config=OpenAPIConfig(title="Test", version="1")).convert()
    ref = document["paths"]["/api/v1/workflow/"]["post"]["responses"]["409"]["content"][MEDIA]["schema"]["$ref"]
    assert set(document["components"]["schemas"][ref.split("/")[-1]]["required"]) == set(body)


def test_openapi_contract(client):
    response = client.get("/docs/openapi.json/")
    assert response.status_code == 200
    document = response.json()
    assert USERS in document["paths"]
    assert "/api/v1/workflow/" not in document["paths"]
    for item in document["paths"].values():
        for operation in item.values():
            if not isinstance(operation, dict) or "responses" not in operation:
                continue
            for status, response in operation["responses"].items():
                if int(status) < 400:
                    assert set(response["content"]) == {"application/json"}
                    continue
                assert set(response["content"]) == {MEDIA}
                reference = response["content"][MEDIA]["schema"]["$ref"].split("/")[-1]
                model = document["components"]["schemas"][reference]
                expected = {"type", "title", "detail", "status", "instance", "request_id"}
                if status == "422":
                    expected.add("errors")
                    assert model["properties"]["errors"]["minItems"] == 1
                assert set(model["required"]) == expected
                assert response["headers"]["X-Request-Id"]["required"]
                if status == "405":
                    assert response["headers"]["Allow"]["required"]
