from django.db import IntegrityError
from psycopg.errors import UniqueViolation

from apps.users.exceptions import RoleAssignmentForbiddenError, UsernameAlreadyExistsError, UserNotFoundError
from apps.users.models import CustomUser
from apps.users.schemas import (
    RequestedRole,
    UserCreateSchema,
    UserFilterQuerySchema,
)


class UserService:
    """Доменная логика работы с пользователями."""

    async def list_users(
        self,
        filters: UserFilterQuerySchema,
    ) -> list[CustomUser]:
        """Вернуть список пользователей с учётом фильтров."""
        queryset = CustomUser.objects.all()
        if filters.usernames:
            queryset = queryset.filter(username__in=filters.usernames)
        if filters.roles:
            queryset = queryset.filter(role__in=filters.roles)
        if filters.search:
            queryset = queryset.filter(email__icontains=filters.search)
        return [user async for user in queryset[: filters.limit]]

    async def create_user(self, payload: UserCreateSchema) -> CustomUser:
        """Создать пользователя, захешировав пароль."""
        try:
            return await CustomUser.objects.acreate_user(
                username=payload.username,
                email=payload.email,
                password=payload.password,
                role=payload.role,
            )
        except IntegrityError as exc:
            cause = exc.__cause__
            # Migration 0002 renamed the table, preserving its original constraint name.
            if (
                isinstance(cause, UniqueViolation)
                and cause.diag.table_name == CustomUser._meta.db_table
                and cause.diag.constraint_name == "users_customuser_username_key"
            ):
                raise UsernameAlreadyExistsError from None
            raise

    async def get_by_id(self, user_id: int) -> CustomUser:
        """Найти пользователя по первичному ключу или бросить доменную ошибку."""
        try:
            return await CustomUser.objects.aget(pk=user_id)
        except CustomUser.DoesNotExist:
            raise UserNotFoundError from None

    async def update_role(self, user_id: int, new_role: RequestedRole) -> CustomUser:
        """Сменить роль пользователя."""
        if new_role == "superroot":
            raise RoleAssignmentForbiddenError
        user = await self.get_by_id(user_id)
        user.role = new_role
        await user.asave(update_fields=["role"])
        return user

    async def update_password(self, user_id: int, new_password: str) -> CustomUser:
        """Сменить пароль пользователя."""
        user = await self.get_by_id(user_id)
        user.set_password(new_password)
        await user.asave(update_fields=["password"])
        return user
