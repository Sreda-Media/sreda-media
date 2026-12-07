"""Session auth accounts: различаем «нет сессии» (401) и «деактивирован» (403)."""

from typing import Self, override

from asgiref.sync import sync_to_async
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest
from dmr import Controller
from dmr.endpoint import Endpoint
from dmr.security.django_session import DjangoSessionAsyncAuth
from dmr.serializer import BaseSerializer

from apps.users.models import CustomUser

_SESSION_USER_KEY = "_auth_user_id"


def _has_deactivated_session(request: HttpRequest) -> bool:
    """Проверить, что в сессии есть пользователь, но он деактивирован.

    Django ``aget_user`` возвращает ``AnonymousUser`` для неактивного пользователя,
    поэтому штатный DMR auth видит «нет пользователя» и отдаёт 401. Ключ сессии
    при этом остаётся — по нему и отличаем деактивацию от отсутствия сессии.
    """
    user_id = request.session.get(_SESSION_USER_KEY)
    if user_id is None:
        return False
    return not CustomUser.objects.filter(pk=user_id, is_active=True).exists()


class CMSSessionAsyncAuth(DjangoSessionAsyncAuth):
    """Django DB-сессия + явный 403 для деактивированной учётной записи."""

    @override
    async def authenticate(
        self,
        endpoint: Endpoint,
        controller: Controller[BaseSerializer],
    ) -> Self | None:
        result = await super().authenticate(endpoint, controller)
        if result is not None:
            return result
        deactivated = await sync_to_async(_has_deactivated_session, thread_sensitive=True)(controller.request)
        if deactivated:
            raise PermissionDenied
        return None
