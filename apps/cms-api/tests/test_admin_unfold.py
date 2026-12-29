"""Регрессионные тесты django-unfold интеграции и технического дашборда."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.test import Client, RequestFactory
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from apps.accounts.admin_dashboard import environment_callback
from apps.accounts.models import AuditEvent, Invitation, ProviderIdentity
from apps.users.models import CustomUser


def _user(username: str, role: str, **flags: object) -> CustomUser:
    defaults: dict[str, object] = {"is_active": True, "is_staff": False, "is_superuser": False, "first_name": ""}
    defaults.update(flags)
    return CustomUser.objects.create_user(username=username, password=None, role=role, **defaults)


def _login_admin(client: Client) -> CustomUser:
    admin = _user("ops-admin", CustomUser.Role.ADMIN, first_name="Алексей")
    client.force_login(admin)
    return admin


def _assert_redirects_to_oidc_login(client: Client, url: str) -> None:
    first = client.get(url)
    assert first.status_code == 302
    assert first["Location"].startswith("/admin/login/?next=")
    assert "Управление доступом и события безопасности" not in first.content.decode()
    second = client.get(first["Location"])
    assert second.status_code == 302
    assert second["Location"].startswith("/cms/login")


@pytest.mark.django_db
def test_admin_dashboard_renders_for_oidc_admin(client):
    _login_admin(client)
    response = client.get("/admin/")
    assert response.status_code == 200
    body = response.content.decode()
    assert "Обзор системы" in body
    assert "Управление доступом и события безопасности" in body
    assert "Сотрудники" in body
    assert "Активные приглашения" in body
    assert "Успешные входы" in body
    assert "Отказы во входе" in body
    assert "Последние события" in body
    assert "Событий аудита пока нет" in body
    assert "password_change" not in body


@pytest.mark.django_db
def test_admin_changelists_filters_and_details_render(client):
    admin = _login_admin(client)
    author = _user("author-1", CustomUser.Role.AUTHOR, first_name="Иван")
    now = timezone.now()
    invitation = Invitation.objects.create(
        token_digest="a" * 64,
        role=CustomUser.Role.EDITOR,
        issued_by=admin,
        expires_at=now + timedelta(days=2),
    )
    identity = ProviderIdentity.objects.create(
        provider=ProviderIdentity.Provider.TELEGRAM,
        subject="tg-sub-canary-999",
        issuer="https://oauth.telegram.org",
        telegram_id=987654321,
        user=author,
        name="Иван",
        preferred_username="ivan",
    )
    event = AuditEvent.objects.create(
        category=AuditEvent.Category.LOGIN_SUCCESS,
        actor=admin,
        subject_user=author,
        invitation=invitation,
        request_id=uuid4(),
    )

    urls = [
        reverse("cms_admin:users_customuser_changelist"),
        reverse("cms_admin:users_customuser_change", args=[author.pk]),
        reverse("cms_admin:accounts_invitation_changelist"),
        f"{reverse('cms_admin:accounts_invitation_changelist')}?status=active",
        f"{reverse('cms_admin:accounts_invitation_changelist')}?status=consumed",
        f"{reverse('cms_admin:accounts_invitation_changelist')}?status=revoked",
        f"{reverse('cms_admin:accounts_invitation_changelist')}?status=expired",
        reverse("cms_admin:accounts_invitation_change", args=[invitation.pk]),
        reverse("cms_admin:accounts_provideridentity_changelist"),
        reverse("cms_admin:accounts_provideridentity_change", args=[identity.pk]),
        reverse("cms_admin:accounts_auditevent_changelist"),
        f"{reverse('cms_admin:accounts_auditevent_changelist')}?category__exact=login_success&period=24h",
        f"{reverse('cms_admin:accounts_auditevent_changelist')}?category__exact=login_failed&period=24h",
        reverse("cms_admin:accounts_auditevent_change", args=[event.pk]),
    ]
    for url in urls:
        response = client.get(url)
        assert response.status_code == 200, url


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "is_active", "is_staff", "is_superuser"),
    [
        (CustomUser.Role.AUTHOR, True, True, True),
        (CustomUser.Role.TRUSTED_AUTHOR, True, True, False),
        (CustomUser.Role.EDITOR, True, True, False),
        (CustomUser.Role.OBSERVER, True, True, True),
        (CustomUser.Role.ADMIN, False, True, True),
    ],
)
def test_non_admin_and_deactivated_users_cannot_access_dashboard(client, role, is_active, is_staff, is_superuser):
    user = _user(f"user-{role}-{is_active}", role, is_active=is_active, is_staff=is_staff, is_superuser=is_superuser)
    client.force_login(user)
    _assert_redirects_to_oidc_login(client, "/admin/")


@pytest.mark.django_db
def test_anonymous_redirected_to_oidc_login(client):
    _assert_redirects_to_oidc_login(client, "/admin/")


@pytest.mark.django_db
def test_password_routes_absent_and_no_password_link_for_usable_password(client):
    admin = _user("usable-pw-admin", CustomUser.Role.ADMIN)
    admin.set_password("StrongTemporaryPass!123")
    admin.save(update_fields=["password"])
    client.force_login(admin)

    dashboard = client.get("/admin/")
    assert dashboard.status_code == 200
    assert "password_change" not in dashboard.content.decode()

    for url_name, args in (
        ("cms_admin:password_change", ()),
        ("cms_admin:password_change_done", ()),
        ("cms_admin:auth_user_password_change", (admin.pk,)),
    ):
        with pytest.raises(NoReverseMatch):
            reverse(url_name, args=args)

    for url in ("/admin/password_change/", "/admin/password_change/done/"):
        assert client.get(url).status_code == 404, url
    pw_user_response = client.get(f"/admin/users/customuser/{admin.pk}/password/", follow=True)
    assert 'type="password"' not in pw_user_response.content.decode()


@pytest.mark.django_db
def test_readonly_permissions_enforced(client):
    admin = _login_admin(client)
    author = _user("readonly-author", CustomUser.Role.AUTHOR)
    for url in (
        reverse("cms_admin:users_customuser_add"),
        reverse("cms_admin:users_customuser_delete", args=[author.pk]),
        reverse("cms_admin:accounts_invitation_add"),
        reverse("cms_admin:accounts_provideridentity_add"),
        reverse("cms_admin:accounts_auditevent_add"),
    ):
        assert client.get(url).status_code == 403, url
    response = client.post(
        reverse("cms_admin:users_customuser_change", args=[author.pk]),
        {"username": "tampered", "role": CustomUser.Role.ADMIN},
    )
    assert response.status_code == 403
    author.refresh_from_db()
    assert author.role == CustomUser.Role.AUTHOR
    assert admin.is_active


@pytest.mark.django_db
def test_section_search_respects_access_and_returns_sections(client):
    _assert_redirects_to_oidc_login(client, "/admin/search/?s=Сотрудники")

    editor = _user("search-editor", CustomUser.Role.EDITOR, is_staff=True, is_superuser=True)
    client.force_login(editor)
    _assert_redirects_to_oidc_login(client, "/admin/search/?s=Сотрудники")

    _login_admin(client)
    found = client.get("/admin/search/?s=Сотрудники")
    assert found.status_code == 200
    body = found.content.decode()
    assert "Сотрудники" in body
    assert reverse("cms_admin:users_customuser_changelist") in body


@pytest.mark.django_db
def test_dashboard_metrics_boundaries_and_warning_state(client):
    admin = _login_admin(client)
    _user("active-editor", CustomUser.Role.EDITOR, is_active=True)
    _user("inactive-author", CustomUser.Role.AUTHOR, is_active=False)

    now = timezone.now()
    # 1 активное приглашение + 3 исключаемых (использовано, отозвано, expires_at <= now)
    Invitation.objects.create(
        token_digest="1" * 64,
        role=CustomUser.Role.AUTHOR,
        issued_by=admin,
        expires_at=now + timedelta(hours=1),
    )
    Invitation.objects.create(
        token_digest="2" * 64,
        role=CustomUser.Role.AUTHOR,
        issued_by=admin,
        expires_at=now + timedelta(hours=1),
        consumed_at=now,
    )
    Invitation.objects.create(
        token_digest="3" * 64,
        role=CustomUser.Role.AUTHOR,
        issued_by=admin,
        expires_at=now + timedelta(hours=1),
        revoked_at=now,
    )
    Invitation.objects.create(
        token_digest="4" * 64,
        role=CustomUser.Role.AUTHOR,
        issued_by=admin,
        expires_at=now - timedelta(seconds=1),
    )

    old_event = AuditEvent.objects.create(category=AuditEvent.Category.LOGIN_SUCCESS)
    old_failed = AuditEvent.objects.create(category=AuditEvent.Category.LOGIN_FAILED)
    AuditEvent.objects.filter(pk__in=[old_event.pk, old_failed.pk]).update(created_at=now - timedelta(hours=25))
    AuditEvent.objects.create(category=AuditEvent.Category.LOGIN_SUCCESS)
    AuditEvent.objects.create(category=AuditEvent.Category.LOGIN_SUCCESS)

    response = client.get("/admin/")
    cards = {card["title"]: card for card in response.context["dashboard_cards"]}
    assert cards["Сотрудники"]["value"] == 3
    assert cards["Сотрудники"]["detail"] == "Активных: 2"
    assert cards["Активные приглашения"]["value"] == 1
    assert cards["Активные приглашения"]["detail"] == "Всего выдано: 4"
    assert cards["Успешные входы"]["value"] == 2
    assert cards["Отказы во входе"]["value"] == 0
    assert cards["Отказы во входе"]["warning"] is False

    AuditEvent.objects.create(category=AuditEvent.Category.LOGIN_FAILED)
    warning_response = client.get("/admin/")
    warning_cards = {card["title"]: card for card in warning_response.context["dashboard_cards"]}
    assert warning_cards["Отказы во входе"]["value"] == 1
    assert warning_cards["Отказы во входе"]["warning"] is True
    assert "sreda-kpi-warning" in warning_response.content.decode()


@pytest.mark.django_db
def test_recent_events_limit_ordering_escaping_and_no_pii_leak(client):
    admin = _login_admin(client)
    canary_token_digest = "f" * 64
    canary_subject = "tg-subject-canary-777"
    canary_tg_id = 555666777
    canary_request_id = uuid4()

    xss_user = _user("xss-user", CustomUser.Role.AUTHOR, first_name="<script>alert(1)</script>")
    ProviderIdentity.objects.create(
        provider=ProviderIdentity.Provider.TELEGRAM,
        subject=canary_subject,
        issuer="https://oauth.telegram.org",
        telegram_id=canary_tg_id,
        user=xss_user,
    )
    invitation = Invitation.objects.create(
        token_digest=canary_token_digest,
        role=CustomUser.Role.AUTHOR,
        issued_by=admin,
        expires_at=timezone.now() + timedelta(days=1),
    )

    same_time = timezone.now()
    created_ids: list[int] = []
    for _ in range(10):
        ev = AuditEvent.objects.create(
            category=AuditEvent.Category.INVITE_ISSUED,
            actor=None,
            subject_user=xss_user,
            invitation=invitation,
            request_id=canary_request_id,
        )
        created_ids.append(ev.pk)
    AuditEvent.objects.filter(pk__in=created_ids).update(created_at=same_time)

    response = client.get("/admin/")
    assert response.status_code == 200
    events = response.context["dashboard_recent_events"]
    assert len(events) == 8
    assert events[0]["detail_url"].endswith(f"/{created_ids[-1]}/change/")
    assert events[0]["actor_display"] == "Система"

    html = response.content.decode()
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    for secret in (canary_token_digest, canary_subject, str(canary_tg_id), str(canary_request_id)):
        assert secret not in html


@pytest.mark.django_db
def test_dashboard_and_audit_changelist_have_bounded_queries(client, django_assert_max_num_queries):
    admin = _login_admin(client)
    now = timezone.now()
    for i in range(12):
        user = _user(f"q-user-{i}", CustomUser.Role.AUTHOR, first_name=f"Сотрудник {i}")
        AuditEvent.objects.create(
            category=AuditEvent.Category.ROLE_CHANGED,
            actor=admin,
            subject_user=user,
        )
        Invitation.objects.create(
            token_digest=f"{i:064x}",
            role=CustomUser.Role.AUTHOR,
            issued_by=admin,
            expires_at=now + timedelta(days=1),
        )
    with django_assert_max_num_queries(12):
        assert client.get("/admin/").status_code == 200
    with django_assert_max_num_queries(12):
        assert client.get(reverse("cms_admin:accounts_auditevent_changelist")).status_code == 200


@pytest.mark.django_db
def test_invitation_revoke_action_uses_service_and_audits(client):
    admin = _login_admin(client)
    invitation = Invitation.objects.create(
        token_digest="9" * 64,
        role=CustomUser.Role.AUTHOR,
        issued_by=admin,
        expires_at=timezone.now() + timedelta(days=1),
    )
    response = client.post(
        reverse("cms_admin:accounts_invitation_changelist"),
        {"action": "revoke_selected", "index": "0", "_selected_action": invitation.pk},
    )
    assert response.status_code == 302
    invitation.refresh_from_db()
    assert invitation.revoked_at is not None
    assert AuditEvent.objects.filter(category=AuditEvent.Category.INVITE_REVOKED, invitation=invitation).exists()


@pytest.mark.django_db
def test_admin_logout_requires_csrf_and_clears_session():
    admin = _user("logout-admin", CustomUser.Role.ADMIN)
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(admin)
    assert strict.post(reverse("cms_admin:logout")).status_code == 403
    assert strict.get("/admin/").status_code == 200

    normal = Client()
    normal.force_login(admin)
    logout_response = normal.post(reverse("cms_admin:logout"))
    assert logout_response.status_code in {200, 302}
    _assert_redirects_to_oidc_login(normal, "/admin/")


@pytest.mark.parametrize(
    ("env_name", "expected"),
    [
        ("dev", ["DEV", "info"]),
        ("staging", ["STAGING", "warning"]),
        ("production", ["PRODUCTION", "danger"]),
        ("unexpected", ["UNKNOWN", ""]),
    ],
)
def test_environment_callback_uses_runtime_config(env_name, expected):
    request = RequestFactory().get("/admin/")
    with patch("apps.accounts.admin_dashboard.get_settings", return_value=SimpleNamespace(environment=env_name)):
        assert environment_callback(request) == expected


@pytest.mark.django_db
def test_issue_invitation_dialog_uses_service_and_audits(client):
    admin = _login_admin(client)
    action_url = reverse("cms_admin:accounts_invitation_issue_invitation")

    get_resp = client.get(action_url)
    assert get_resp.status_code == 200
    assert "Новое приглашение" in get_resp.content.decode()

    post_resp = client.post(
        action_url,
        {
            "_form_submitted": "1",
            "role": CustomUser.Role.EDITOR,
            "ttl_preset": "86400",
            "custom_ttl_seconds": "7200",
        },
    )
    assert post_resp.status_code == 200
    assert "no-store" in post_resp["Cache-Control"]
    body = post_resp.content.decode()
    assert "#invite=" in body
    assert "Редактор" in body
    assert "7200 сек." in body

    invitation = Invitation.objects.get(role=CustomUser.Role.EDITOR, issued_by=admin)
    assert AuditEvent.objects.filter(
        category=AuditEvent.Category.INVITE_ISSUED,
        actor=admin,
        invitation=invitation,
    ).exists()


@pytest.mark.django_db
def test_issue_invitation_dialog_denies_non_admin_and_invalid_ttl(client):
    editor = _user("dialog-editor", CustomUser.Role.EDITOR, is_staff=True, is_superuser=True)
    client.force_login(editor)
    _assert_redirects_to_oidc_login(client, reverse("cms_admin:accounts_invitation_issue_invitation"))

    _login_admin(client)
    bad_ttl = client.post(
        reverse("cms_admin:accounts_invitation_issue_invitation"),
        {
            "_form_submitted": "1",
            "role": CustomUser.Role.AUTHOR,
            "ttl_preset": "604800",
            "custom_ttl_seconds": "10",
        },
    )
    assert bad_ttl.status_code == 200
    assert Invitation.objects.count() == 0
