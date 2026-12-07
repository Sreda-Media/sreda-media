"""Доменная логика чтения пользователей; парольные сценарии закрыты в 0.2."""

from django.core.exceptions import PermissionDenied

from apps.accounts.policy import can_manage_accounts
from apps.users.exceptions import UserNotFoundError
from apps.users.models import CustomUser
from apps.users.schemas import UserFilterQuerySchema


class UserService:
    """Доменная логика работы с пользователями."""

    async def list_users(self, actor: CustomUser, filters: UserFilterQuerySchema) -> list[CustomUser]:
        """Вернуть список пользователей с учётом фильтров (AUTH-04)."""
        if not can_manage_accounts(actor):
            raise PermissionDenied
        queryset = CustomUser.objects.all()
        if filters.usernames:
            queryset = queryset.filter(username__in=filters.usernames)
        if filters.roles:
            queryset = queryset.filter(role__in=filters.roles)
        if filters.search:
            queryset = queryset.filter(email__icontains=filters.search)
        return [user async for user in queryset[: filters.limit]]

    async def get_by_id(self, actor: CustomUser, user_id: int) -> CustomUser:
        """Найти пользователя по первичному ключу или бросить доменную ошибку."""
        if not can_manage_accounts(actor):
            raise PermissionDenied
        try:
            return await CustomUser.objects.aget(pk=user_id)
        except CustomUser.DoesNotExist:
            raise UserNotFoundError from None
