"""Админка пользователей: read-only форма, операции только через сервис."""

from typing import cast

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.db.models import QuerySet
from django.http import HttpRequest
from django.urls import URLPattern
from django.utils.safestring import SafeString
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.decorators import display
from unfold.forms import UserChangeForm

from apps.accounts.admin_dashboard import ROLE_DISPLAY, render_role_badge
from apps.accounts.admin_site import PASSWORD_URL_NAMES, cms_admin_site
from apps.accounts.policy import can_manage_accounts
from apps.accounts.ports import SystemClock
from apps.accounts.services import AccountAdminService
from apps.users.models import CustomUser


@admin.register(CustomUser, site=cms_admin_site)
class CustomUserAdmin(UserAdmin, UnfoldModelAdmin):
    """Управление сотрудниками: без парольной формы и без password bypass.

    Django model permissions не выдаются: штатная форма редактирования закрыта,
    а смена роли и деактивация идут через AccountAdminService с аудитом.
    """

    form = UserChangeForm
    fieldsets = (
        (None, {"fields": ("username",)}),
        ("Персональные данные", {"fields": ("first_name", "last_name", "email")}),
        ("Статус", {"fields": ("uid", "role", "is_active")}),
        ("Права", {"fields": ("groups", "user_permissions")}),
        ("Даты", {"fields": ("last_login", "date_joined")}),
    )
    readonly_fields = ("uid", "is_staff", "is_superuser", "last_login", "date_joined")
    add_fieldsets = ()
    list_display = ("username", "first_name", "display_role", "display_active", "is_staff")
    list_filter = ("role", "is_active")
    ordering = ("-date_joined", "-pk")
    actions = (
        "deactivate_accounts",
        "set_role_author",
        "set_role_trusted_author",
        "set_role_editor",
        "set_role_observer",
        "set_role_admin",
    )

    @display(description="Роль", ordering="role")
    def display_role(self, obj: CustomUser) -> SafeString:
        return render_role_badge(obj.role, ROLE_DISPLAY.get(obj.role) or str(obj.role))

    @display(
        description="Статус",
        ordering="is_active",
        label={"active": "success", "inactive": "danger"},
    )
    def display_active(self, obj: CustomUser) -> tuple[str, str]:
        return ("active", "Активен") if obj.is_active else ("inactive", "Деактивирован")

    def has_module_permission(self, request: HttpRequest) -> bool:
        """Видимость модуля определяет политика CMS, а не Django permissions."""
        return can_manage_accounts(cast("CustomUser", request.user))

    def has_view_permission(self, request: HttpRequest, obj: CustomUser | None = None) -> bool:
        """Просмотр каталога доступен только уполномоченному admin."""
        return can_manage_accounts(cast("CustomUser", request.user))

    def has_change_permission(self, request: HttpRequest, obj: CustomUser | None = None) -> bool:
        """Штатная форма редактирования закрыта: роль меняет только сервис."""
        return False

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Создание сотрудника — только через OIDC-приглашение."""
        return False

    def has_delete_permission(self, request: HttpRequest, obj: CustomUser | None = None) -> bool:
        """Удаление сотрудников через admin не поддерживается."""
        return False

    def get_urls(self) -> list[URLPattern]:
        """Убрать штатный маршрут смены пароля (NFR-SEC-01)."""
        return [route for route in super().get_urls() if (getattr(route, "name", "") or "") not in PASSWORD_URL_NAMES]

    @admin.action(description="Деактивировать выбранных сотрудников")
    def deactivate_accounts(self, request: HttpRequest, queryset: QuerySet[CustomUser]) -> None:
        """AUTH-04: тот же application service, что и для API/admin."""
        self._set_active_flag(request, queryset)

    @admin.action(description="Роль: автор")
    def set_role_author(self, request: HttpRequest, queryset: QuerySet[CustomUser]) -> None:
        self._set_role(request, queryset, CustomUser.Role.AUTHOR)

    @admin.action(description="Роль: доверенный автор")
    def set_role_trusted_author(self, request: HttpRequest, queryset: QuerySet[CustomUser]) -> None:
        self._set_role(request, queryset, CustomUser.Role.TRUSTED_AUTHOR)

    @admin.action(description="Роль: редактор")
    def set_role_editor(self, request: HttpRequest, queryset: QuerySet[CustomUser]) -> None:
        self._set_role(request, queryset, CustomUser.Role.EDITOR)

    @admin.action(description="Роль: наблюдатель")
    def set_role_observer(self, request: HttpRequest, queryset: QuerySet[CustomUser]) -> None:
        self._set_role(request, queryset, CustomUser.Role.OBSERVER)

    @admin.action(description="Роль: администратор")
    def set_role_admin(self, request: HttpRequest, queryset: QuerySet[CustomUser]) -> None:
        self._set_role(request, queryset, CustomUser.Role.ADMIN)

    def _set_active_flag(self, request: HttpRequest, queryset: QuerySet[CustomUser]) -> None:
        service = AccountAdminService(_clock())
        actor = cast("CustomUser", request.user)
        for user_id in queryset.values_list("pk", flat=True):
            service.deactivate(actor, user_id)

    def _set_role(self, request: HttpRequest, queryset: QuerySet[CustomUser], role: str) -> None:
        service = AccountAdminService(_clock())
        actor = cast("CustomUser", request.user)
        for user_id in queryset.values_list("pk", flat=True):
            service.update_role(actor, user_id, role)


def _clock() -> SystemClock:
    """Явные часы для аудита админских действий."""
    return SystemClock()
