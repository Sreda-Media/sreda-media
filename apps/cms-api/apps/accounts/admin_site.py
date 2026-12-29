"""Согласованная админка Django с тем же OIDC-входом (AUTH-04, ADR 0009 § 4)."""

from typing import Any, cast
from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import URLPattern, URLResolver
from unfold.dataclasses import SearchResult
from unfold.sites import UnfoldAdminSite

from apps.accounts.policy import can_manage_accounts
from apps.accounts.services import admin_return_path
from apps.users.models import CustomUser

# Парольный flow закрыт (NFR-SEC-01): штатная смена пароля пользователя и
# собственная смена пароля администратора недоступны даже с model permissions.
PASSWORD_URL_NAMES = frozenset({"auth_user_password_change", "password_change", "password_change_done"})


class CMSAdminSite(UnfoldAdminSite):
    """Админка без парольного bypass: доступ по активной роли admin."""

    site_header = "Среда"
    site_title = "Среда · Администрирование"
    index_title = "Обзор системы"

    def has_permission(self, request: HttpRequest) -> bool:
        """Явное право управления пользователями, не неявный superuser."""
        return can_manage_accounts(cast("CustomUser", request.user))

    def login(self, request: HttpRequest, extra_context: dict | None = None) -> HttpResponse:  # type: ignore[override]
        """Никакой парольной формы: переход на OIDC-вход CMS и обратно в allowlist."""
        next_url = request.POST.get("next") or request.GET.get("next") or ""
        safe_next = admin_return_path(next_url) or "/admin/"
        return HttpResponseRedirect(f"/cms/login?{urlencode({'next': safe_next})}")

    def get_urls(self) -> list[URLPattern | URLResolver]:
        """Убрать штатные маршруты смены пароля из всей админки."""
        return [route for route in super().get_urls() if (getattr(route, "name", "") or "") not in PASSWORD_URL_NAMES]

    def _search_apps(self, app_list: list[dict[str, Any]], search_term: str) -> list[SearchResult]:
        """Отключить дефолтный поиск по app_list: навигация ищется через search_sections."""
        return []


cms_admin_site = CMSAdminSite(name="cms_admin")
