"""Конфигурация темы, навигации и дашборда django-unfold для «Среды»."""

from typing import Any

from django.http import HttpRequest
from django.templatetags.static import static
from django.urls import reverse_lazy


def _logo_light(_request: HttpRequest) -> str:
    return static("accounts/admin/logo-light.svg")


def _logo_dark(_request: HttpRequest) -> str:
    return static("accounts/admin/logo-dark.svg")


def _favicon(_request: HttpRequest) -> str:
    return static("accounts/admin/favicon.svg")


def _custom_css(_request: HttpRequest) -> str:
    return static("accounts/admin/sreda-admin.css")


_ADMIN_PERMISSION = "apps.accounts.admin_dashboard.has_admin_access"

UNFOLD: dict[str, Any] = {
    "SITE_TITLE": "Среда · Администрирование",
    "SITE_HEADER": "Среда",
    "SITE_SUBHEADER": "Администрирование",
    "SITE_URL": "/",
    "SITE_ICON": {
        "light": _logo_light,
        "dark": _logo_dark,
    },
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "type": "image/svg+xml",
            "href": _favicon,
        },
    ],
    "STYLES": [_custom_css],
    "SHOW_HISTORY": False,
    "SHOW_VIEW_ON_SITE": False,
    "THEME": None,
    "ENVIRONMENT": "apps.accounts.admin_dashboard.environment_callback",
    "DASHBOARD_CALLBACK": "apps.accounts.admin_dashboard.dashboard_callback",
    "COLORS": {
        "base": {
            "50": "oklch(98.5% 0 0)",
            "100": "oklch(97% 0 0)",
            "200": "oklch(92.2% 0 0)",
            "300": "oklch(87% 0 0)",
            "400": "oklch(70.8% 0 0)",
            "500": "oklch(55.6% 0 0)",
            "600": "oklch(43.9% 0 0)",
            "700": "oklch(37.1% 0 0)",
            "800": "oklch(26.9% 0 0)",
            "900": "oklch(20.5% 0 0)",
            "950": "oklch(14.5% 0 0)",
        },
        "primary": {
            "50": "oklch(98.2% 0.024 88)",
            "100": "oklch(95.6% 0.052 86)",
            "200": "oklch(90.8% 0.095 84)",
            "300": "oklch(86% 0.132 82)",
            "400": "oklch(82% 0.14 82)",
            "500": "oklch(75% 0.155 78)",
            "600": "oklch(55% 0.14 66)",
            "700": "oklch(47% 0.125 62)",
            "800": "oklch(39% 0.105 58)",
            "900": "oklch(32% 0.085 55)",
            "950": "oklch(22% 0.058 52)",
        },
        "font": {
            "subtle-light": "var(--color-base-500)",
            "subtle-dark": "var(--color-base-400)",
            "default-light": "var(--color-base-600)",
            "default-dark": "var(--color-base-300)",
            "important-light": "var(--color-base-900)",
            "important-dark": "var(--color-base-100)",
        },
    },
    "COMMAND": {
        "search_models": False,
        "show_history": False,
        "search_callback": "apps.accounts.admin_dashboard.search_sections",
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "ОБЗОР",
                "items": [
                    {
                        "title": "Обзор системы",
                        "icon": "dashboard",
                        "link": reverse_lazy("cms_admin:index"),
                        "permission": _ADMIN_PERMISSION,
                    },
                ],
            },
            {
                "title": "УПРАВЛЕНИЕ ДОСТУПОМ",
                "separator": True,
                "items": [
                    {
                        "title": "Сотрудники",
                        "icon": "group",
                        "link": reverse_lazy("cms_admin:users_customuser_changelist"),
                        "permission": _ADMIN_PERMISSION,
                    },
                    {
                        "title": "Приглашения",
                        "icon": "mail",
                        "link": reverse_lazy("cms_admin:accounts_invitation_changelist"),
                        "permission": _ADMIN_PERMISSION,
                    },
                    {
                        "title": "Внешние привязки",
                        "icon": "link",
                        "link": reverse_lazy("cms_admin:accounts_provideridentity_changelist"),
                        "permission": _ADMIN_PERMISSION,
                    },
                ],
            },
            {
                "title": "БЕЗОПАСНОСТЬ",
                "separator": True,
                "items": [
                    {
                        "title": "Журнал аудита",
                        "icon": "shield",
                        "link": reverse_lazy("cms_admin:accounts_auditevent_changelist"),
                        "permission": _ADMIN_PERMISSION,
                    },
                ],
            },
        ],
    },
}
