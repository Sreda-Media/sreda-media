"""Verify auth throttling and DB sessions across two Daphne processes."""

import os
import secrets
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from django.db import connection
from redis import Redis
from redis.exceptions import RedisError
from testcontainers.core.container import DockerContainer

from apps.accounts.models import Invitation
from apps.accounts.ports import SystemClock
from apps.accounts.services import InvitationService
from config.runtime import get_settings
from tests.test_auth_containers import _docker_available

START = "/api/v1/auth/telegram/start/"
CALLBACK = "/api/v1/auth/telegram/callback/"
INVITATIONS = "/api/v1/auth/invitations/"
ME = "/api/v1/auth/me/"
CSRF = "/api/v1/auth/csrf/"
LOGOUT = "/api/v1/auth/logout/"
UNAVAILABLE = "urn:cms:error:throttle-unavailable"

_SERVE = """
import sys
from daphne.server import Server
from django.conf import settings
from config.asgi import application
from tests.conftest import FakeOidcPort, _build_container

settings.__DISHKA_CONTAINER__ = _build_container(FakeOidcPort())
Server(application=application, endpoints=[f"tcp:{sys.argv[1]}:interface=127.0.0.1"]).run()
"""


def _wait_for(check):
    deadline = monotonic() + 15
    while monotonic() < deadline:
        with suppress(RedisError, httpx.TransportError):
            if check():
                return
        sleep(0.1)
    pytest.fail("Service did not become ready")


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def _replica(valkey_url, log_file):
    port = _free_port()
    db = connection.settings_dict
    env = os.environ | {
        "DJANGO_ENV": "dev",
        "DJANGO_ALLOWED_HOSTS": "127.0.0.1",
        "CMS_THROTTLE_REDIS_URL": valkey_url,
        **{f"POSTGRES_{key}": str(db[key]) for key in ("USER", "PASSWORD", "HOST", "PORT")},
        "POSTGRES_DB": db["NAME"],
    }
    origin = f"http://127.0.0.1:{port}"
    with (
        log_file.open("wb") as log,
        subprocess.Popen(  # noqa: S603 - fixed test script and assigned port
            [sys.executable, "-c", _SERVE, str(port)],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        ) as process,
    ):
        try:
            _wait_for(lambda: httpx.get(f"{origin}/readyz", timeout=1, trust_env=False).status_code == 200)
            yield origin
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


def _login_post(client, origin, path, body, ip):
    assert client.get(origin + CSRF).status_code == 204
    return client.post(
        origin + path,
        json=body,
        headers={"X-CSRFToken": client.cookies["csrftoken"], "X-Forwarded-For": ip},
    )


def _limited_request(origin, path, ip):
    with httpx.Client(timeout=5, trust_env=False) as client:
        if path == CALLBACK:
            return client.get(origin + path, headers={"X-Forwarded-For": ip})
        body = {"role": "author"} if path == INVITATIONS else {}
        return _login_post(client, origin, path, body, ip)


def _assert_shared_limits(origins, valkey_client):
    for path, limit, permitted in [(START, 10, 200), (CALLBACK, 20, 400), (INVITATIONS, 30, 401)]:
        with ThreadPoolExecutor(max_workers=12) as executor:
            futures = [executor.submit(_limited_request, origins[i % 2], path, "192.0.2.1") for i in range(limit + 8)]
            responses = [future.result() for future in futures]
        assert sorted(response.status_code for response in responses) == [permitted] * limit + [429] * 8
        assert all(int(response.headers["Retry-After"]) > 0 for response in responses if response.status_code == 429)
        assert _limited_request(origins[1], path, "192.0.2.2").status_code == permitted

    keys = list(valkey_client.scan_iter(match="ClientAddr::*"))
    assert len(keys) == 6
    for key in keys:
        assert 0 < valkey_client.ttl(key) <= 60
        valkey_client.pexpire(key, 1)
    _wait_for(lambda: not list(valkey_client.scan_iter(match="ClientAddr::*")))
    assert _limited_request(origins[0], START, "192.0.2.1").status_code == 200


def _assert_outage(origin, client, box, valkey_client):
    container = box.get_wrapped_container()
    container.pause()
    try:
        for path in (START, CALLBACK, INVITATIONS):
            response = _limited_request(origin, path, "192.0.2.3")
            assert response.status_code == 503
            assert response.json()["type"] == UNAVAILABLE
        callback = client.get(origin + CALLBACK, headers={"Sec-Fetch-Mode": "navigate"})
        assert callback.status_code == 303
        assert parse_qs(urlsplit(callback.headers["Location"]).query)["auth_problem"] == [UNAVAILABLE]
        assert client.get(origin + ME).status_code == 200
        assert client.get(origin + "/readyz").status_code == 200
        assert _login_post(client, origin, LOGOUT, {}, "192.0.2.3").status_code == 204
        assert client.get(origin + ME).status_code == 401
    finally:
        container.unpause()
    assert _limited_request(origin, START, "192.0.2.3").status_code == 200

    for _ in range(10):
        assert _limited_request(origin, START, "192.0.2.4").status_code == 200
    container.restart(timeout=5)
    _wait_for(valkey_client.ping)
    assert _limited_request(origin, START, "192.0.2.4").status_code == 429


@pytest.mark.django_db(transaction=True)
def test_real_valkey_and_postgres_across_replicas(tmp_path):
    if not _docker_available():
        if os.environ.get("CI") == "true":
            pytest.fail("Docker must be available in CI for the two-replica Valkey check")
        pytest.skip("Two-replica Valkey check requires Docker")

    invite = InvitationService(get_settings(), SystemClock()).issue_system_invitation("admin")
    token = parse_qs(urlsplit(invite).fragment)["invite"][0]
    password = secrets.token_hex(24)
    port = _free_port()
    with (
        DockerContainer("valkey/valkey:8.0.13-alpine")
        .with_command(f"valkey-server --appendonly yes --appendfsync everysec --requirepass {password}")
        .with_bind_ports(6379, port) as box
    ):
        valkey_url = f"redis://:{password}@{box.get_container_host_ip()}:{port}/0"
        with (
            Redis.from_url(valkey_url, socket_timeout=1) as valkey_client,
            httpx.Client(timeout=5, trust_env=False) as client,
            _replica(valkey_url, tmp_path / "replica-b.log") as replica_b,
        ):
            _wait_for(valkey_client.ping)
            with _replica(valkey_url, tmp_path / "replica-a.log") as replica_a:
                _assert_shared_limits((replica_a, replica_b), valkey_client)
                started = _login_post(client, replica_a, START, {"invitation_token": token}, "192.0.2.5")
                assert started.status_code == 200
                state = parse_qs(urlsplit(started.json()["authorization_url"]).query)["state"][0]
                for _ in range(9):
                    assert _limited_request(replica_a, START, "192.0.2.5").status_code == 200

            completed = client.get(replica_b + CALLBACK, params={"state": state, "code": "integration-code"})
            assert completed.status_code == 303
            profile = client.get(replica_b + ME).json()
            assert profile["role"] == "admin"
            assert Invitation.objects.filter(consumed_at__isnull=False).count() == 1
            with _replica(valkey_url, tmp_path / "replica-a-restarted.log") as restarted:
                assert client.get(restarted + ME).json() == profile
                assert _limited_request(restarted, START, "192.0.2.5").status_code == 429
            _assert_outage(replica_b, client, box, valkey_client)
            assert Invitation.objects.count() == 1
