from django.urls import path as django_path
from dmr.openapi import OpenAPIConfig, build_schema
from dmr.openapi.views import OpenAPIJsonView, SwaggerView
from dmr.routing import Router, path

from apps.accounts.admin_site import cms_admin_site
from apps.accounts.views import (
    CsrfController,
    InvitationCollectionController,
    LogoutController,
    MeController,
    TelegramCallbackController,
    TelegramStartController,
)
from apps.core.health.views import HealthController, ReadyController
from apps.users.views import UserCollectionController, UserDetailController

# API-роутер версии v1
api_v1_router = Router(
    "api/v1/",
    [
        # Прототипные маршруты управления пользователями: парольные flow закрыты в 0.2.
        path("users/", UserCollectionController.as_view(), name="users-collection"),
        # Важно: имя параметра <int:user_id> должно совпадать с полем в UserPathSchema
        path("users/<int:user_id>/", UserDetailController.as_view(), name="users-detail"),
        # AUTH-01–04 (docs/specs/auth-telegram-oidc.md § 5).
        path("auth/csrf/", CsrfController.as_view(), name="auth-csrf"),
        path("auth/invitations/", InvitationCollectionController.as_view(), name="auth-invitations"),
        path("auth/telegram/start/", TelegramStartController.as_view(), name="auth-telegram-start"),
        path("auth/telegram/callback/", TelegramCallbackController.as_view(), name="auth-telegram-callback"),
        path("auth/me/", MeController.as_view(), name="auth-me"),
        path("auth/logout/", LogoutController.as_view(), name="auth-logout"),
    ],
)

OPENAPI_CONFIG = OpenAPIConfig(
    title="Sreda Media API",
    version="1.0.0",
    description="REST API платформы Sreda Media.",
)

# Runtime-схема содержит только смонтированные ниже операции.
schema = build_schema(api_v1_router, config=OPENAPI_CONFIG)

urlpatterns = [
    # Классическая админка: вход только через проверенную OIDC-identity (AUTH-04).
    django_path("admin/", cms_admin_site.urls),
    # Роуты API
    api_v1_router.to_urlpatterns(namespace="api-v1"),
    # Документация OpenAPI и Swagger UI
    django_path("docs/openapi.json/", OpenAPIJsonView.as_view(schema), name="openapi"),
    django_path("docs/swagger/", SwaggerView.as_view(schema), name="swagger"),
    # Эксплуатационные пробы (NFR-OPS-04, ADR 0006 §1, ADR 0015 §4).
    # В корне, вне api_v1_router и вне OpenAPI: это не контракт контента.
    path("healthz", HealthController.as_view(), name="healthz"),
    path("readyz", ReadyController.as_view(), name="readyz"),
]
