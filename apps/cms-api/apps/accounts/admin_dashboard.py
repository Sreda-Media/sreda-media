"""Read-only данные, навигация и визуальные хелперы админки Unfold."""

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, cast

from django.db.models import Count, Q
from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import SafeString
from unfold.dataclasses import SearchResult

from apps.accounts.models import AuditEvent, Invitation
from apps.accounts.policy import can_manage_accounts
from apps.users.models import CustomUser
from config.runtime import get_settings

RECENT_EVENTS_LIMIT = 8
LOGIN_WINDOW_HOURS = 24

_ROLE_BADGE_MODIFIERS: dict[str, str] = {
    CustomUser.Role.ADMIN: "admin",
    CustomUser.Role.EDITOR: "editor",
    CustomUser.Role.TRUSTED_AUTHOR: "trusted-author",
    CustomUser.Role.AUTHOR: "author",
    CustomUser.Role.OBSERVER: "observer",
}

AUDIT_CATEGORY_DISPLAY: dict[str, str] = {str(value): str(label) for value, label in AuditEvent.Category.choices}
ROLE_DISPLAY: dict[str, str] = {str(value): str(label) for value, label in CustomUser.Role.choices}

AUDIT_CATEGORY_LABELS: dict[str, str] = {
    AuditEvent.Category.INVITE_ISSUED: "info",
    AuditEvent.Category.INVITE_REVOKED: "warning",
    AuditEvent.Category.INVITE_CONSUMED: "success",
    AuditEvent.Category.LOGIN_SUCCESS: "success",
    AuditEvent.Category.LOGIN_FAILED: "danger",
    AuditEvent.Category.ROLE_CHANGED: "primary",
    AuditEvent.Category.ACCOUNT_DEACTIVATED: "warning",
    AuditEvent.Category.ACTION_DENIED: "danger",
}

AUDIT_CATEGORY_ICONS: dict[str, str] = {
    AuditEvent.Category.INVITE_ISSUED: "mail",
    AuditEvent.Category.INVITE_REVOKED: "cancel_schedule_send",
    AuditEvent.Category.INVITE_CONSUMED: "mark_email_read",
    AuditEvent.Category.LOGIN_SUCCESS: "login",
    AuditEvent.Category.LOGIN_FAILED: "gpp_maybe",
    AuditEvent.Category.ROLE_CHANGED: "admin_panel_settings",
    AuditEvent.Category.ACCOUNT_DEACTIVATED: "person_off",
    AuditEvent.Category.ACTION_DENIED: "block",
}

_ENVIRONMENT_BADGES: dict[str, tuple[str, str]] = {
    "dev": ("DEV", "info"),
    "staging": ("STAGING", "warning"),
    "production": ("PRODUCTION", "danger"),
}

_SYSTEM_ACTOR_LABELS: dict[str, str] = {
    AuditEvent.Category.INVITE_ISSUED: "Система",
    AuditEvent.Category.INVITE_CONSUMED: "Telegram OIDC",
    AuditEvent.Category.LOGIN_SUCCESS: "Telegram OIDC",
    AuditEvent.Category.LOGIN_FAILED: "Внешний запрос",
    AuditEvent.Category.ACTION_DENIED: "Внешний запрос",
}


@dataclass(frozen=True, slots=True)
class _SectionEntry:
    title: str
    group: str
    icon: str
    url_name: str
    keywords: tuple[str, ...]


_NAVIGATION_SECTIONS: tuple[_SectionEntry, ...] = (
    _SectionEntry(
        title="Обзор системы",
        group="Обзор",
        icon="dashboard",
        url_name="cms_admin:index",
        keywords=("обзор", "дашборд", "главная", "dashboard", "index"),
    ),
    _SectionEntry(
        title="Сотрудники",
        group="Управление доступом",
        icon="group",
        url_name="cms_admin:users_customuser_changelist",
        keywords=("сотрудники", "пользователи", "роли", "users", "customuser"),
    ),
    _SectionEntry(
        title="Приглашения",
        group="Управление доступом",
        icon="mail",
        url_name="cms_admin:accounts_invitation_changelist",
        keywords=("приглашения", "инвайты", "invitations", "invitation"),
    ),
    _SectionEntry(
        title="Внешние привязки",
        group="Управление доступом",
        icon="link",
        url_name="cms_admin:accounts_provideridentity_changelist",
        keywords=("внешние привязки", "telegram", "oidc", "provider", "identity"),
    ),
    _SectionEntry(
        title="Журнал аудита",
        group="Безопасность",
        icon="shield",
        url_name="cms_admin:accounts_auditevent_changelist",
        keywords=("журнал аудита", "аудит", "безопасность", "события", "audit", "auditevent"),
    ),
)


def has_admin_access(request: HttpRequest) -> bool:
    """Проверить доступ к технической админке через действующую политику CMS."""
    return can_manage_accounts(cast("CustomUser", request.user))


def environment_callback(_request: HttpRequest) -> list[str]:
    """Вернуть бейдж текущего окружения из typed runtime config."""
    env_name = get_settings().environment
    label, variant = _ENVIRONMENT_BADGES.get(env_name, ("UNKNOWN", ""))
    return [label, variant]


def render_role_badge(role: str, label: str) -> SafeString:
    """Безопасно отрендерить цветной бейдж роли сотрудника."""
    modifier = _ROLE_BADGE_MODIFIERS.get(role, "author")
    return format_html('<span class="sreda-badge sreda-badge--{}">{}</span>', modifier, label)


def search_sections(request: HttpRequest, search_term: str) -> list[SearchResult]:
    """Поиск только по статическим разделам навигации без обращения к данным БД."""
    if not has_admin_access(request):
        return []
    query = search_term.strip().lower()
    if not query:
        return []
    results: list[SearchResult] = []
    for section in _NAVIGATION_SECTIONS:
        haystack = (section.title.lower(), section.group.lower(), *section.keywords)
        if any(query in token for token in haystack):
            results.append(
                SearchResult(
                    title=section.title,
                    description=section.group,
                    link=reverse(section.url_name),
                    icon=section.icon,
                )
            )
    return results


def dashboard_callback(request: HttpRequest, context: dict[str, Any]) -> dict[str, Any]:
    """Собрать показатели и последние события аудита для главной страницы админки."""
    if not has_admin_access(request):
        return context

    now = timezone.now()
    since_24h = now - timedelta(hours=LOGIN_WINDOW_HOURS)

    user_stats = CustomUser.objects.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=Q(is_active=True)),
    )
    invitation_stats = Invitation.objects.aggregate(
        total=Count("pk"),
        active=Count(
            "pk",
            filter=Q(consumed_at__isnull=True, revoked_at__isnull=True, expires_at__gt=now),
        ),
    )
    login_stats = AuditEvent.objects.filter(created_at__gte=since_24h).aggregate(
        success=Count("pk", filter=Q(category=AuditEvent.Category.LOGIN_SUCCESS)),
        failed=Count("pk", filter=Q(category=AuditEvent.Category.LOGIN_FAILED)),
    )
    recent_events = list(
        AuditEvent.objects.select_related("actor", "subject_user").order_by("-created_at", "-pk")[:RECENT_EVENTS_LIMIT]
    )

    audit_list_url = reverse("cms_admin:accounts_auditevent_changelist")
    failed_count = login_stats["failed"]

    context["title"] = "Обзор системы"
    context["subtitle"] = "Управление доступом и события безопасности"
    context["dashboard_cards"] = [
        {
            "title": "Сотрудники",
            "value": user_stats["total"],
            "detail": f"Активных: {user_stats['active']}",
            "icon": "group",
            "href": reverse("cms_admin:users_customuser_changelist"),
            "warning": False,
        },
        {
            "title": "Активные приглашения",
            "value": invitation_stats["active"],
            "detail": f"Всего выдано: {invitation_stats['total']}",
            "icon": "mail",
            "href": f"{reverse('cms_admin:accounts_invitation_changelist')}?status=active",
            "warning": False,
        },
        {
            "title": "Успешные входы",
            "value": login_stats["success"],
            "detail": "За последние 24 часа",
            "icon": "login",
            "href": f"{audit_list_url}?category__exact={AuditEvent.Category.LOGIN_SUCCESS}&period=24h",
            "warning": False,
        },
        {
            "title": "Отказы во входе",
            "value": failed_count,
            "detail": "За последние 24 часа",
            "icon": "gpp_maybe",
            "href": f"{audit_list_url}?category__exact={AuditEvent.Category.LOGIN_FAILED}&period=24h",
            "warning": failed_count > 0,
        },
    ]
    context["dashboard_recent_events"] = [
        {
            "category_label": AUDIT_CATEGORY_DISPLAY.get(event.category, event.category),
            "category_icon": AUDIT_CATEGORY_ICONS.get(event.category, "history"),
            "category_variant": AUDIT_CATEGORY_LABELS.get(event.category, ""),
            "actor_display": (
                _format_user_label(event.actor)
                if event.actor is not None
                else _SYSTEM_ACTOR_LABELS.get(event.category, "Система")
            ),
            "subject_display": _format_user_label(event.subject_user) if event.subject_user is not None else "—",
            "created_at": event.created_at,
            "detail_url": reverse("cms_admin:accounts_auditevent_change", args=[event.pk]),
        }
        for event in recent_events
    ]
    context["dashboard_audit_list_url"] = audit_list_url
    return context


def _format_user_label(user: CustomUser) -> str:
    """Вернуть безопасную подпись пользователя без чувствительных идентификаторов."""
    return user.get_full_name().strip() or user.username
