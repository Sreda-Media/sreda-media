"""Сценарии гонки и ASGI-сессий: переиспользуются на штатном PG и на testcontainers.

Вынесены отдельно, чтобы один и тот же инвариант проверялся и в локальном
запуске, и в CI с реальным PostgreSQL из Docker.
"""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, unquote, urlsplit

from asgiref.sync import sync_to_async
from django.db import connections
from django.test import AsyncClient

from apps.accounts.models import Invitation, ProviderIdentity
from apps.accounts.ports import SystemClock, VerifiedIdentity
from apps.accounts.services import AccountAdminService, InvitationService, LoginService
from apps.users.models import CustomUser
from config.runtime import get_settings

START = "/api/v1/auth/telegram/start/"
CALLBACK = "/api/v1/auth/telegram/callback/"
ME = "/api/v1/auth/me/"
LOGOUT = "/api/v1/auth/logout/"
ISSUER = "https://oauth.telegram.org"


def _token_from(invite_url: str) -> str:
    return unquote(urlsplit(invite_url).fragment.split("=", 1)[1])


def _identity(subject: str, telegram_id: int) -> VerifiedIdentity:
    return VerifiedIdentity(
        subject=subject,
        issuer=ISSUER,
        telegram_id=telegram_id,
        name="Сотрудник",
        preferred_username="staff",
    )


def race_scenario(port) -> dict:
    """Две настоящие параллельные транзакции PostgreSQL борются за один invite."""
    admin = CustomUser.objects.create_user(username="race-admin", password=None, role=CustomUser.Role.ADMIN)
    invite_url = InvitationService(get_settings(), SystemClock()).issue(admin, CustomUser.Role.AUTHOR)
    assert token_digest_not_raw(invite_url)  # digest в БД, raw только в ссылке
    invitation = Invitation.objects.get()
    flow = {"invitation_id": invitation.pk}
    service = LoginService(port, get_settings(), SystemClock())
    barrier = threading.Barrier(2)

    def consume(identity: VerifiedIdentity) -> str:
        # У каждого потока своё соединение; иначе гонки не будет.
        connections.close_all()
        try:
            barrier.wait(timeout=15)
            service._finalize(identity, flow)
        except Exception as exc:
            return type(exc).__name__
        else:
            return "ok"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(consume, [_identity("race-sub-1", 111), _identity("race-sub-2", 222)]))

    return {
        "outcomes": outcomes,
        "ok_count": outcomes.count("ok"),
        "rejected": [name for name in outcomes if name != "ok"],
        "authors": CustomUser.objects.filter(role=CustomUser.Role.AUTHOR).count(),
        "identities": ProviderIdentity.objects.count(),
        "consumed": Invitation.objects.get(pk=invitation.pk).consumed_at is not None,
    }


def token_digest_not_raw(invite_url: str) -> bool:
    """Raw-токен не восстановим из БД (ADR 0009 § 2)."""
    raw = _token_from(invite_url)
    return raw not in {inv.token_digest for inv in Invitation.objects.all()}


async def _issue_invite() -> str:
    return await sync_to_async(
        lambda: InvitationService(get_settings(), SystemClock()).issue_system_invitation(CustomUser.Role.AUTHOR),
        thread_sensitive=True,
    )()


async def asgi_flow_scenario() -> dict:
    """Реальный ASGI-стек (AsyncClient): session flow, ротация ключа, logout."""
    token = _token_from(await _issue_invite())
    client = AsyncClient()

    started = await client.post(START, {"invitation_token": token}, content_type="application/json")
    assert started.status_code == 200
    query = parse_qs(urlsplit(started.json()["authorization_url"]).query)
    state = query["state"][0]

    completed = await client.get(CALLBACK, {"state": state, "code": "auth-code"})
    me = await client.get(ME)
    replay = await client.get(CALLBACK, {"state": state, "code": "auth-code"})
    logged_out = await client.post(LOGOUT)
    after_logout = await client.get(ME)
    # sync_to_async открывает соединения в single_thread_executor; закрываем их там же,
    # иначе pytest-django не сможет удалить тестовую БД при teardown.
    await sync_to_async(connections.close_all, thread_sensitive=True)()

    return {
        "started": started.status_code,
        "completed": completed.status_code,
        "location": completed.get("Location"),
        "me": me.status_code,
        "role": me.json().get("role") if me.status_code == 200 else None,
        "replay": replay.status_code,
        "logged_out": logged_out.status_code,
        "after_logout": after_logout.status_code,
    }


async def asgi_deactivated_scenario() -> dict:
    """После деактивации старая cookie не даёт чтения, и это 403, а не 401."""
    token = _token_from(await _issue_invite())
    client = AsyncClient()
    started = await client.post(START, {"invitation_token": token}, content_type="application/json")
    state = parse_qs(urlsplit(started.json()["authorization_url"]).query)["state"][0]
    await client.get(CALLBACK, {"state": state, "code": "auth-code"})
    me_response = await client.get(ME)
    before = me_response.status_code
    target_uid = me_response.json()["uid"]

    def deactivate() -> None:
        actor = CustomUser.objects.create_user(username="deact-admin", password=None, role=CustomUser.Role.ADMIN)
        # Контейнерная БД module-scoped: в ней могут быть авторы из предыдущих
        # тестов, поэтому деактивируем именно пользователя этого сценария.
        target = CustomUser.objects.get(uid=target_uid)
        AccountAdminService(SystemClock()).deactivate(actor, target.pk)

    await sync_to_async(deactivate, thread_sensitive=True)()
    response = await client.get(ME)
    await sync_to_async(connections.close_all, thread_sensitive=True)()
    return {
        "before": before,
        "after": response.status_code,
        "type": response.json().get("type") if response.status_code >= 400 else None,
    }


def run_async(scenario) -> dict:
    """Запустить async-сценарий из sync-теста без pytest-asyncio."""
    return asyncio.run(scenario())
