"""Read-only регистрация моделей accounts в согласованной админке."""

from datetime import timedelta
from typing import Any, cast

from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone
from django.utils.safestring import SafeString
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.decorators import display

from apps.accounts.admin_dashboard import (
    AUDIT_CATEGORY_DISPLAY,
    AUDIT_CATEGORY_LABELS,
    ROLE_DISPLAY,
    render_role_badge,
)
from apps.accounts.admin_site import cms_admin_site
from apps.accounts.models import AuditEvent, Invitation, ProviderIdentity
from apps.accounts.policy import can_manage_accounts
from apps.accounts.ports import SystemClock
from apps.accounts.services import InvitationService
from apps.users.models import CustomUser

_INVITATION_STATUS_LABELS: dict[str, str] = {
    "active": "success",
    "consumed": "info",
    "revoked": "danger",
    "expired": "warning",
}
_PROVIDER_DISPLAY: dict[str, str] = {str(value): str(label) for value, label in ProviderIdentity.Provider.choices}


class InvitationStatusFilter(admin.SimpleListFilter):
    """Фильтр состояния приглашения по правилам InvitationService."""

    title = "Статус"
    parameter_name = "status"

    def lookups(self, request: HttpRequest, model_admin: Any) -> list[tuple[str, str]]:
        return [
            ("active", "Активно"),
            ("consumed", "Использовано"),
            ("revoked", "Отозвано"),
            ("expired", "Истекло"),
        ]

    def queryset(self, request: HttpRequest, queryset: QuerySet[Invitation]) -> QuerySet[Invitation]:
        now = timezone.now()
        value = self.value()
        if value == "active":
            return queryset.filter(consumed_at__isnull=True, revoked_at__isnull=True, expires_at__gt=now)
        if value == "consumed":
            return queryset.filter(consumed_at__isnull=False)
        if value == "revoked":
            return queryset.filter(consumed_at__isnull=True, revoked_at__isnull=False)
        if value == "expired":
            return queryset.filter(consumed_at__isnull=True, revoked_at__isnull=True, expires_at__lte=now)
        return queryset


class AuditPeriodFilter(admin.SimpleListFilter):
    """Фильтр периода событий журнала аудита для переходов с дашборда."""

    title = "Период"
    parameter_name = "period"

    def lookups(self, request: HttpRequest, model_admin: Any) -> list[tuple[str, str]]:
        return [
            ("24h", "За последние 24 часа"),
            ("7d", "За последние 7 дней"),
        ]

    def queryset(self, request: HttpRequest, queryset: QuerySet[AuditEvent]) -> QuerySet[AuditEvent]:
        now = timezone.now()
        value = self.value()
        if value == "24h":
            return queryset.filter(created_at__gte=now - timedelta(hours=24))
        if value == "7d":
            return queryset.filter(created_at__gte=now - timedelta(days=7))
        return queryset


class _ReadOnlyCMSAdmin(UnfoldModelAdmin):  # type: ignore[misc]
    """Общие разрешения read-only админки CMS."""

    def has_module_permission(self, request: HttpRequest) -> bool:
        return can_manage_accounts(cast("CustomUser", request.user))

    def has_view_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return can_manage_accounts(cast("CustomUser", request.user))

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Invitation, site=cms_admin_site)
class InvitationAdmin(_ReadOnlyCMSAdmin):
    """Приглашения: только просмотр и отзыв через application service."""

    list_display = ("id", "display_role", "display_status", "issued_by", "issued_by_system", "expires_at", "created_at")
    list_filter = (InvitationStatusFilter, "role", "issued_by_system")
    list_select_related = ("issued_by", "consumed_by")
    ordering = ("-created_at", "-pk")
    readonly_fields = (
        "token_digest",
        "role",
        "issued_by",
        "issued_by_system",
        "expires_at",
        "revoked_at",
        "consumed_at",
        "consumed_by",
        "created_at",
    )
    actions = ("revoke_selected",)

    @display(description="Роль", ordering="role")
    def display_role(self, obj: Invitation) -> SafeString:
        return render_role_badge(obj.role, ROLE_DISPLAY.get(obj.role) or str(obj.role))

    @display(description="Статус", label=_INVITATION_STATUS_LABELS)
    def display_status(self, obj: Invitation) -> tuple[str, str]:
        if obj.consumed_at is not None:
            return ("consumed", "Использовано")
        if obj.revoked_at is not None:
            return ("revoked", "Отозвано")
        if obj.expires_at <= timezone.now():
            return ("expired", "Истекло")
        return ("active", "Активно")

    @admin.action(description="Отозвать выбранные приглашения")
    def revoke_selected(self, request: HttpRequest, queryset: QuerySet[Invitation]) -> None:
        """Отзыв идёт через InvitationService.revoke, а не через форму."""
        service = InvitationService(_settings(), SystemClock())
        actor = cast("CustomUser", request.user)
        for invitation_id in queryset.values_list("pk", flat=True):
            service.revoke(actor, invitation_id)


@admin.register(ProviderIdentity, site=cms_admin_site)
class ProviderIdentityAdmin(_ReadOnlyCMSAdmin):
    """Внешние привязки: только просмотр, изменение и удаление запрещены."""

    list_display = ("display_provider", "subject", "telegram_id", "user", "created_at")
    list_filter = ("provider",)
    list_select_related = ("user",)
    ordering = ("-created_at", "-pk")
    readonly_fields = (
        "provider",
        "subject",
        "issuer",
        "telegram_id",
        "user",
        "name",
        "preferred_username",
        "created_at",
    )

    @display(
        description="Провайдер",
        ordering="provider",
        label={ProviderIdentity.Provider.TELEGRAM: "info"},
    )
    def display_provider(self, obj: ProviderIdentity) -> tuple[str, str]:
        return (obj.provider, _PROVIDER_DISPLAY.get(obj.provider) or str(obj.provider))


@admin.register(AuditEvent, site=cms_admin_site)
class AuditEventAdmin(_ReadOnlyCMSAdmin):
    """Закрытый аудит: только чтение, удаление запрещено."""

    list_display = ("display_category", "actor", "subject_user", "created_at")
    list_filter = ("category", AuditPeriodFilter, "created_at")
    list_select_related = ("actor", "subject_user", "invitation")
    ordering = ("-created_at", "-pk")
    readonly_fields = ("category", "actor", "subject_user", "invitation", "request_id", "created_at")

    @display(description="Событие", ordering="category", label=AUDIT_CATEGORY_LABELS)
    def display_category(self, obj: AuditEvent) -> tuple[str, str]:
        return (obj.category, AUDIT_CATEGORY_DISPLAY.get(obj.category) or str(obj.category))


def _settings() -> Any:
    from config.runtime import get_settings  # noqa: PLC0415

    return get_settings()
