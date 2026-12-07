"""Read-only регистрация моделей accounts в согласованной админке."""

from typing import Any, cast

from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest

from apps.accounts.admin_site import cms_admin_site
from apps.accounts.models import AuditEvent, Invitation, ProviderIdentity
from apps.accounts.policy import can_manage_accounts
from apps.accounts.ports import SystemClock
from apps.accounts.services import InvitationService
from apps.users.models import CustomUser


class _ReadOnlyCMSAdmin(admin.ModelAdmin):  # type: ignore[misc]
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

    list_display = ("id", "role", "issued_by", "issued_by_system", "expires_at", "revoked_at", "consumed_at")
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

    list_display = ("provider", "subject", "telegram_id", "user", "created_at")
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


@admin.register(AuditEvent, site=cms_admin_site)
class AuditEventAdmin(_ReadOnlyCMSAdmin):
    """Закрытый аудит: только чтение, удаление запрещено."""

    list_display = ("category", "actor", "subject_user", "created_at")
    readonly_fields = ("category", "actor", "subject_user", "invitation", "request_id", "created_at")


def _settings() -> Any:
    from config.runtime import get_settings  # noqa: PLC0415

    return get_settings()
