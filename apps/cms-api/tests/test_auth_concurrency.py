"""Реальная гонка и ASGI-сессии на штатном PostgreSQL (запускается всегда).

Дубликат этих сценариев на testcontainers — ``test_auth_containers.py``:
там тот же код, но база поднимается в Docker для воспроизводимого CI.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from unittest.mock import patch

import pytest
from django.contrib.sessions.backends.db import SessionStore
from django.db import connection, connections, transaction

from apps.accounts.exceptions import InvalidAuthFlowError, InvitationGoneError
from apps.accounts.models import Invitation, ProviderIdentity
from apps.accounts.ports import SystemClock
from apps.accounts.schemas import TelegramCallbackQuerySchema
from apps.accounts.services import FLOW_SESSION_KEY, InvitationService, LoginService, _take_flow_once
from apps.users.models import CustomUser
from config.runtime import get_settings
from tests.auth_scenarios import (
    asgi_deactivated_scenario,
    asgi_flow_scenario,
    race_scenario,
    run_async,
)


@pytest.mark.django_db(transaction=True)
def test_ac3_invite_consume_is_atomic_under_parallel_transactions(fake_oidc):
    """Два потока → две независимые транзакции → ровно один сотрудник."""
    result = race_scenario(fake_oidc)
    assert result["ok_count"] == 1, result
    assert result["rejected"] and all("Gone" in name or "Conflict" in name for name in result["rejected"]), result
    assert result["authors"] == 1
    assert result["identities"] == 1
    assert result["consumed"] is True


@pytest.mark.django_db(transaction=True)
def test_parallel_callbacks_take_session_flow_once():
    clock = SystemClock()
    session = SessionStore()
    session[FLOW_SESSION_KEY] = {"state": "same-state", "created_at": clock.timestamp()}
    session["unrelated"] = "preserved"
    session.save()
    query = TelegramCallbackQuerySchema(state="same-state", code="code")
    barrier = Barrier(2)

    def claim_flow():
        request_session = SessionStore(session.session_key)
        assert FLOW_SESSION_KEY in request_session
        try:
            barrier.wait(timeout=10)
            _take_flow_once(request_session, query, 600, clock)
        except InvalidAuthFlowError:
            return False
        finally:
            connections.close_all()
        return True

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [executor.submit(claim_flow) for _ in range(2)]
        assert sorted(result.result(timeout=15) for result in results) == [False, True]
    saved = SessionStore(session.session_key)
    assert FLOW_SESSION_KEY not in saved
    assert saved["unrelated"] == "preserved"


@pytest.mark.django_db(transaction=True)
def test_invitation_expiry_is_checked_after_lock(fake_oidc):
    clock = SystemClock()
    settings = get_settings()
    InvitationService(settings, clock).issue_system_invitation(CustomUser.Role.AUTHOR)
    invitation = Invitation.objects.get()
    service = LoginService(fake_oidc, settings, clock)
    current_time = invitation.expires_at - timedelta(seconds=1)
    waiting_for_lock = Event()

    def signal_lock(execute, sql, params, many, context):
        if "accounts_invitation" in sql and "FOR UPDATE" in sql:
            waiting_for_lock.set()
        return execute(sql, params, many, context)

    def finalize():
        try:
            with connection.execute_wrapper(signal_lock):
                return service._finalize(fake_oidc.identity, {"invitation_id": invitation.pk})
        finally:
            connections.close_all()

    with patch.object(clock, "now", side_effect=lambda: current_time), ThreadPoolExecutor(max_workers=1) as executor:
        with transaction.atomic():
            Invitation.objects.select_for_update().get(pk=invitation.pk)
            pending = executor.submit(finalize)
            assert waiting_for_lock.wait(timeout=10)
            current_time = invitation.expires_at
        with pytest.raises(InvitationGoneError):
            pending.result(timeout=10)
    invitation.refresh_from_db()
    assert invitation.consumed_at is None
    assert not ProviderIdentity.objects.exists()
    assert not CustomUser.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_asgi_session_flow_pops_state_once(fake_oidc):
    """AsyncClient = ASGI handler: попытка однократна, ключ сессии ротируется."""
    result = run_async(asgi_flow_scenario)
    assert result == {
        "started": 200,
        "completed": 303,
        "location": "/cms/",
        "me": 200,
        "role": "author",
        "replay": 400,
        "logged_out": 204,
        "after_logout": 401,
    }, result


@pytest.mark.django_db(transaction=True)
def test_asgi_deactivated_session_is_forbidden(fake_oidc):
    """Деактивированная открытая сессия → 403, а не 401 и не 200."""
    result = run_async(asgi_deactivated_scenario)
    assert result == {
        "before": 200,
        "after": 403,
        "type": "urn:cms:error:permission-denied",
    }, result
