"""AC-1, AC-2, AC-3, AC-5, AC-8: сквозной auth-контракт с подменённым Telegram."""

import logging
from io import StringIO
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from django.core.management import call_command
from django.test import Client

from apps.accounts.exceptions import IdentityVerificationError, ProviderUnavailableError
from apps.accounts.models import AuditEvent, Invitation, ProviderIdentity
from apps.accounts.ports import SystemClock, VerifiedIdentity
from apps.accounts.services import AccountAdminService, InvitationService
from apps.users.models import CustomUser
from config.runtime import get_settings

INVITATIONS = "/api/v1/auth/invitations/"
START = "/api/v1/auth/telegram/start/"
CALLBACK = "/api/v1/auth/telegram/callback/"
ME = "/api/v1/auth/me/"
LOGOUT = "/api/v1/auth/logout/"
CSRF = "/api/v1/auth/csrf/"


def make_user(username: str, role: str, *, active: bool = True) -> CustomUser:
    return CustomUser.objects.create_user(username=username, password=None, role=role, is_active=active)


def force_admin(client: Client, role: str = CustomUser.Role.ADMIN) -> CustomUser:
    user = make_user(f"admin-{role}", role)
    client.force_login(user)
    return user


def issue_invite(client: Client, role: str = CustomUser.Role.AUTHOR) -> str:
    response = client.post(INVITATIONS, {"role": role}, content_type="application/json")
    assert response.status_code == 201
    return response.json()["invite_url"]


def token_from(invite_url: str) -> str:
    fragment = urlsplit(invite_url).fragment
    assert fragment.startswith("invite=")
    return unquote(fragment.split("=", 1)[1])


def start(client: Client, token: str | None = None, *, return_path: str | None = None) -> str:
    body = {"invitation_token": token} if token else {}
    if return_path is not None:
        body["next"] = return_path
    response = client.post(START, body, content_type="application/json")
    assert response.status_code == 200, response.content
    return response.json()["authorization_url"]


def state_from(authorization_url: str) -> str:
    return parse_qs(urlsplit(authorization_url).query)["state"][0]


def callback(client: Client, state: str, *, code: str = "auth-code", error: str | None = None):
    query = {"state": state}
    if error is not None:
        query["error"] = error
    else:
        query["code"] = code
    return client.get(CALLBACK, query)


@pytest.mark.django_db
def test_full_flow_through_real_oidc_adapter(mock_oidc_provider, client):
    """Адаптер (discovery/JWKS/подпись) не разваливается в связке с контроллерами."""
    force_admin(client)
    token = token_from(issue_invite(client))
    actor = Client()

    authorization_url = start(actor, token)
    query = parse_qs(urlsplit(authorization_url).query)
    assert query["response_type"] == ["code"]
    assert query["code_challenge_method"] == ["S256"]
    # Мок «запоминает» nonce из authorization URL, как это делает провайдер.
    mock_oidc_provider.nonce = query["nonce"][0]
    mock_oidc_provider.code_challenge = query["code_challenge"][0]

    assert callback(actor, query["state"][0]).status_code == 303
    assert actor.get(ME).json()["role"] == CustomUser.Role.AUTHOR
    assert any(path.endswith("/.well-known/openid-configuration") for path in mock_oidc_provider.paths)
    assert any(path.endswith("/jwks") for path in mock_oidc_provider.paths)
    assert any(path.endswith("/token") for path in mock_oidc_provider.paths)


@pytest.mark.django_db
def test_audit_event_keeps_request_correlation_id(fake_oidc, client):
    """ADR 0005: аудит хранит request_id, но не private payload."""
    force_admin(client)
    invite_url = issue_invite(client)
    event = AuditEvent.objects.get(category=AuditEvent.Category.INVITE_ISSUED)
    assert event.request_id is not None
    assert invite_url not in str(event.__dict__)


@pytest.mark.django_db
def test_ac1_invite_login_logout_and_repeat_login(fake_oidc, client):
    force_admin(client)
    invite_url = issue_invite(client, CustomUser.Role.AUTHOR)
    token = token_from(invite_url)
    assert token not in str(Invitation.objects.values_list("token_digest", flat=True))
    admin = CustomUser.objects.get(username="admin-admin")

    actor = Client()
    state = state_from(start(actor, token))
    response = callback(actor, state)
    assert response.status_code == 303
    assert response["Location"] == "/cms/"

    me = actor.get(ME)
    assert me.status_code == 200
    profile = me.json()
    assert profile["role"] == CustomUser.Role.AUTHOR
    assert profile["is_active"] is True
    uid = profile["uid"]

    identity = ProviderIdentity.objects.get()
    assert identity.subject == fake_oidc.identity.subject
    assert identity.telegram_id == fake_oidc.identity.telegram_id
    assert identity.preferred_username == fake_oidc.identity.preferred_username
    staff = CustomUser.objects.get(role=CustomUser.Role.AUTHOR)
    # Provider-данные остаются в Identity: доменный username — локальный плейсхолдер.
    assert staff.username.startswith("staff-")
    assert str(fake_oidc.identity.telegram_id) not in staff.username
    assert staff.first_name == fake_oidc.identity.name
    assert CustomUser.objects.filter(role=CustomUser.Role.AUTHOR).count() == 1
    assert Invitation.objects.get().consumed_at is not None

    assert actor.post(LOGOUT).status_code == 204

    # Повторный вход без приглашения и с изменённым username: та же учётная запись.
    fake_oidc.identity = VerifiedIdentity(
        subject=fake_oidc.identity.subject,
        issuer=fake_oidc.identity.issuer,
        telegram_id=fake_oidc.identity.telegram_id,
        name="Аня Иванова",
        preferred_username="anya_new",
    )
    again = Client()
    state2 = state_from(start(again))
    assert callback(again, state2).status_code == 303
    profile2 = again.get(ME).json()
    assert profile2["uid"] == uid
    assert profile2["role"] == CustomUser.Role.AUTHOR
    assert CustomUser.objects.filter(role=CustomUser.Role.AUTHOR).count() == 1
    assert ProviderIdentity.objects.count() == 1
    assert Invitation.objects.get().consumed_by_id is not None
    assert AuditEvent.objects.filter(category=AuditEvent.Category.LOGIN_SUCCESS).count() == 2
    assert admin.role == CustomUser.Role.ADMIN


@pytest.mark.django_db
def test_ac2_demote_then_deactivate(fake_oidc, client):
    admin = force_admin(client)
    invite_url = issue_invite(client, CustomUser.Role.EDITOR)
    actor = Client()
    state = state_from(start(actor, token_from(invite_url)))
    assert callback(actor, state).status_code == 303
    editor = CustomUser.objects.get(role=CustomUser.Role.EDITOR)

    service = AccountAdminService(SystemClock())
    service.update_role(admin, editor.pk, CustomUser.Role.OBSERVER)

    # Изменение из уже открытой вкладки отклонено; чтение ещё доступно.
    forbidden = actor.post(INVITATIONS, {"role": CustomUser.Role.AUTHOR}, content_type="application/json")
    assert forbidden.status_code == 403
    assert editor.pk == CustomUser.objects.get(pk=editor.pk).pk
    assert actor.get(ME).status_code == 200

    service.deactivate(admin, editor.pk)
    assert actor.get(ME).status_code == 403
    assert actor.get(ME).json()["type"] == "urn:cms:error:permission-denied"


@pytest.mark.django_db
def test_ac3_preview_does_not_consume_and_race_creates_one_user(fake_oidc, client):
    force_admin(client)
    invite_url = issue_invite(client)
    token = token_from(invite_url)
    # Preview: ссылка просто открыта, POST start ещё не выполнен.
    assert token_from(invite_url) == token
    assert Invitation.objects.get().consumed_at is None

    first, second = Client(), Client()
    state_a = state_from(start(first, token))
    state_b = state_from(start(second, token))
    ok = callback(first, state_a)
    # Второй сотрудник завершает тот же invite: приглашение уже погашено.
    # Второй сотрудник завершает тот же invite: приглашение уже погашено.
    fake_oidc.identity = VerifiedIdentity(
        subject="telegram-sub-2",
        issuer=fake_oidc.identity.issuer,
        telegram_id=987654321,
        name="Борис",
        preferred_username="boris",
    )
    other = callback(second, state_b)
    assert ok.status_code == 303
    assert other.status_code == 410
    assert CustomUser.objects.filter(role=CustomUser.Role.AUTHOR).count() == 1
    assert ProviderIdentity.objects.count() == 1


@pytest.mark.django_db
def test_ac3_revoke_between_start_and_callback_rolls_back(fake_oidc, client):
    admin = force_admin(client)
    invite_url = issue_invite(client)
    token = token_from(invite_url)
    actor = Client()
    state = state_from(start(actor, token))
    InvitationService(get_settings(), SystemClock()).revoke(admin, Invitation.objects.get().pk)
    assert callback(actor, state).status_code == 410
    assert CustomUser.objects.filter(role=CustomUser.Role.AUTHOR).count() == 0
    assert Invitation.objects.get().consumed_at is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("scenario", "expected_status", "expected_type"),
    [
        ("no_invite", 403, "urn:cms:error:invitation-required"),
        ("foreign_session", 400, "urn:cms:error:invalid-auth-flow"),
        ("replay", 400, "urn:cms:error:invalid-auth-flow"),
        ("bad_nonce", 401, "urn:cms:error:unauthorized"),
        ("provider_denied", 403, "urn:cms:error:provider-denied"),
        ("provider_down", 503, "urn:cms:error:provider-unavailable"),
    ],
)
def test_ac4_failures_never_open_cms(fake_oidc, client, scenario, expected_status, expected_type):
    force_admin(client)
    invite_url = issue_invite(client)
    token = token_from(invite_url)
    actor = Client()

    state = state_from(start(actor)) if scenario == "no_invite" else state_from(start(actor, token))

    if scenario == "foreign_session":
        response = callback(Client(), state)
    elif scenario == "replay":
        assert callback(actor, state).status_code == 303
        response = callback(actor, state)
    elif scenario == "bad_nonce":
        fake_oidc.error = IdentityVerificationError()
        response = callback(actor, state)
    elif scenario == "provider_denied":
        response = callback(actor, state, error="access_denied")
    elif scenario == "provider_down":
        fake_oidc.error = ProviderUnavailableError()
        response = callback(actor, state)
    else:
        response = callback(actor, state)

    assert response.status_code == expected_status, response.content
    assert response.json()["type"] == expected_type
    if scenario == "replay":
        # Первый callback уже открыл CMS; повторный запрещён, но сессия сохранена.
        assert actor.get(ME).status_code == 200
        assert CustomUser.objects.filter(role=CustomUser.Role.AUTHOR).count() == 1
        assert Invitation.objects.get().consumed_at is not None
        return
    assert actor.get(ME).status_code == 401
    assert Invitation.objects.get().consumed_at is None
    assert CustomUser.objects.filter(role=CustomUser.Role.AUTHOR).count() == 0


@pytest.mark.django_db
def test_ac5_csrf_and_invitation_matrix(fake_oidc, client):
    admin = force_admin(client)
    editor = make_user("editor", CustomUser.Role.EDITOR)

    # Редактор не может выдать роль editor/admin (AC-5).
    client.force_login(editor)
    assert (
        client.post(INVITATIONS, {"role": CustomUser.Role.EDITOR}, content_type="application/json").status_code == 403
    )
    assert client.post(INVITATIONS, {"role": CustomUser.Role.ADMIN}, content_type="application/json").status_code == 403
    assert (
        client.post(INVITATIONS, {"role": CustomUser.Role.AUTHOR}, content_type="application/json").status_code == 201
    )

    # Legacy member без сопоставления не получает CMS-доступ.
    client.force_login(make_user("legacy", CustomUser.Role.MEMBER))
    assert (
        client.post(INVITATIONS, {"role": CustomUser.Role.AUTHOR}, content_type="application/json").status_code == 403
    )

    strict = Client(enforce_csrf_checks=True)
    csrf_start = strict.post(START, {}, content_type="application/json")
    assert csrf_start.status_code == 403
    assert csrf_start.json()["type"] == "urn:cms:error:csrf-failed"

    strict.force_login(admin)
    csrf_logout = strict.post(LOGOUT)
    assert csrf_logout.status_code == 403

    # GET csrf выдаёт cookie; после него POST проходит.
    assert strict.get(CSRF).status_code == 204
    assert "csrftoken" in strict.cookies


@pytest.mark.django_db
def test_ac8_bootstrap_admin_invite(fake_oidc, client):
    member = make_user("legacy", CustomUser.Role.MEMBER)
    out = StringIO()
    call_command("issue_admin_invite", stdout=out)
    invite_url = out.getvalue().strip()
    assert invite_url.startswith(get_settings().cms_public_origin)
    invitation = Invitation.objects.get()
    assert invitation.role == CustomUser.Role.ADMIN
    assert invitation.issued_by_system is True
    assert AuditEvent.objects.filter(category=AuditEvent.Category.INVITE_ISSUED).exists()

    actor = Client()
    admin_path = "/admin/users/customuser/"
    state = state_from(start(actor, token_from(invite_url), return_path=admin_path))
    completed = callback(actor, state)
    assert completed.status_code == 303
    assert completed["Location"] == admin_path
    assert actor.get(ME).json()["role"] == CustomUser.Role.ADMIN
    assert actor.get(admin_path).status_code == 200
    for action in ("set_role_observer", "deactivate_accounts"):
        response = actor.post(admin_path, {"action": action, "index": "0", "_selected_action": member.pk})
        assert response.status_code == 302
    member.refresh_from_db()
    assert member.role == CustomUser.Role.OBSERVER
    assert not member.is_active
    assert AuditEvent.objects.filter(category=AuditEvent.Category.ROLE_CHANGED, subject_user=member).count() == 1
    assert AuditEvent.objects.filter(category=AuditEvent.Category.ACCOUNT_DEACTIVATED, subject_user=member).count() == 1

    member.role = CustomUser.Role.MEMBER
    member.is_active = True
    member.save(update_fields=["role", "is_active"])
    client.force_login(member)
    assert (
        client.post(INVITATIONS, {"role": CustomUser.Role.AUTHOR}, content_type="application/json").status_code == 403
    )
    assert client.get(ME).status_code == 403


@pytest.mark.django_db
def test_browser_callback_refusal_redirects_to_login_once(fake_oidc, client):
    state = state_from(start(client, return_path="/admin/../docs/"))
    query = {"state": state, "error": "access_denied"}
    response = client.get(CALLBACK, query, headers={"Sec-Fetch-Mode": "navigate"})
    assert response.status_code == 303
    location = urlsplit(response["Location"])
    assert location.path == "/cms/login"
    assert parse_qs(location.query) == {"auth_error": ["403"], "request_id": [response["X-Request-Id"]]}
    assert state not in response["Location"]
    assert client.get(CALLBACK, query).json()["type"] == "urn:cms:error:invalid-auth-flow"


@pytest.mark.django_db
@pytest.mark.parametrize(("retry", "expected_status"), [(True, 303), (False, 403)])
def test_retry_after_callback_failure_uses_invitation_only_on_request(fake_oidc, client, retry, expected_status):
    force_admin(client)
    token = token_from(issue_invite(client))
    actor = Client()
    state = state_from(start(actor, token))
    fake_oidc.error = IdentityVerificationError()
    assert callback(actor, state).status_code == 401
    assert Invitation.objects.get().consumed_at is None

    fake_oidc.error = None
    response = actor.post(START, {"retry": retry}, content_type="application/json")
    assert response.status_code == 200
    retry_state = state_from(response.json()["authorization_url"])
    assert retry_state != state
    assert callback(actor, state).status_code == 400
    assert callback(actor, retry_state).status_code == expected_status
    assert (Invitation.objects.get().consumed_at is not None) is retry


@pytest.mark.django_db
def test_stale_callback_keeps_current_flow_and_rejects_external_return(fake_oidc, client):
    force_admin(client)
    token = token_from(issue_invite(client, CustomUser.Role.ADMIN))
    actor = Client()
    old_state = state_from(start(actor))
    state = state_from(start(actor, token, return_path="//other.example/admin/"))
    assert callback(actor, old_state).status_code == 400
    completed = callback(actor, state)
    assert completed.status_code == 303
    assert completed["Location"] == "/cms/"


@pytest.mark.django_db
def test_ac6_sensitive_params_never_reach_logs(fake_oidc, client):
    """AC-6: invite, code, state и verifier не попадают в stdout/отчёты ошибок."""
    canary_code = "CANARY-auth-code-canary"
    force_admin(client)
    token = token_from(issue_invite(client))
    actor = Client()
    stream = StringIO()
    with patch.object(logging.getLogger("cms").handlers[0], "stream", stream):
        state = state_from(start(actor, token))
        fake_oidc.error = IdentityVerificationError()
        assert callback(actor, state, code=canary_code).status_code == 401
    log = stream.getvalue()
    for secret in (canary_code, token, state, "code_verifier", "client_secret"):
        assert secret not in log
