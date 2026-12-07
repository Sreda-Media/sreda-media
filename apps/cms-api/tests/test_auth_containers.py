"""Те же сценарии на реальном PostgreSQL из Docker (testcontainers).

В окружении без Docker модуль честно скипается — это НЕ заменяет
``test_auth_concurrency.py``, который выполняет те же проверки на штатном PG.
В CI с Docker оба набора должны быть зелёными.
"""

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connections

from tests.auth_scenarios import (
    asgi_deactivated_scenario,
    asgi_flow_scenario,
    race_scenario,
    run_async,
)


def _docker_available() -> bool:
    """Проверить доступность демона Docker до запуска контейнеров."""
    try:
        import docker  # noqa: PLC0415

        client = docker.from_env()
        try:
            client.ping()
        finally:
            client.close()
    except Exception:
        return False
    return True


pytestmark = pytest.mark.skipif(
    not _docker_available(),
    reason="Docker недоступен: testcontainers-тесты требуют демон Docker",
)


@pytest.fixture(scope="module")
def container_db(django_db_setup, django_db_blocker):
    """Поднять PostgreSQL в контейнере и направить на него Django ORM."""
    from testcontainers.community.postgres import PostgresContainer  # noqa: PLC0415

    original_db = dict(settings.DATABASES["default"])
    original_conn = dict(connections.settings["default"])

    with PostgresContainer("postgres:18-alpine") as pg:
        container_cfg = {
            "NAME": pg.dbname,
            "USER": pg.username,
            "PASSWORD": pg.password,
            "HOST": pg.get_container_host_ip(),
            "PORT": int(pg.get_exposed_port(5432)),
        }
        with django_db_blocker.unblock():
            settings.DATABASES["default"].update(container_cfg)
            connections.close_all()
            connections.settings["default"].update(container_cfg)
            call_command("migrate", verbosity=0, interactive=False)
            try:
                yield container_cfg
            finally:
                connections.close_all()
                settings.DATABASES["default"].clear()
                settings.DATABASES["default"].update(original_db)
                connections.settings["default"].clear()
                connections.settings["default"].update(original_conn)


@pytest.mark.usefixtures("container_db")
def test_ac3_invite_consume_is_atomic_on_testcontainers(fake_oidc):
    """AC-3: две независимые транзакции в контейнерном PostgreSQL."""
    result = race_scenario(fake_oidc)
    assert result["ok_count"] == 1, result
    assert result["authors"] == 1
    assert result["identities"] == 1
    assert result["consumed"] is True


@pytest.mark.usefixtures("container_db")
def test_asgi_session_flow_on_testcontainers(fake_oidc):
    """ASGI + DB-сессии на контейнерном PostgreSQL."""
    result = run_async(asgi_flow_scenario)
    assert result["completed"] == 303
    assert result["me"] == 200
    assert result["replay"] == 400
    assert result["after_logout"] == 401


@pytest.mark.usefixtures("container_db")
def test_asgi_deactivated_session_on_testcontainers(fake_oidc):
    """Деактивация в контейнерном PostgreSQL: 403 для старой cookie."""
    result = run_async(asgi_deactivated_scenario)
    assert result["before"] == 200
    assert result["after"] == 403
