"""Прототипные контроллеры управления пользователями (без парольных flow)."""

from typing import cast, final

from asgiref.sync import sync_to_async
from dmr import Body, Headers, NewHeader, Path, Query, modify
from dmr_dishka import FromDishka, inject

from apps.accounts.auth import CMSSessionAsyncAuth
from apps.accounts.services import AccountAdminService
from apps.users.models import CustomUser
from apps.users.schemas import (
    ClientHeadersSchema,
    UserFilterQuerySchema,
    UserPathSchema,
    UserResponseSchema,
    UserUpdateRoleSchema,
)
from apps.users.services import UserService
from config.api_controller import ApiController


@final
class UserCollectionController(ApiController):
    """Контроллер списка пользователей: создание с паролем закрыто (NFR-SEC-01)."""

    csrf_exempt = False
    auth = (CMSSessionAsyncAuth(),)

    @modify(headers={"X-API-Resource": NewHeader(value="users-collection")})
    @inject
    async def get(
        self,
        parsed_query: Query[UserFilterQuerySchema],
        parsed_headers: Headers[ClientHeadersSchema],
        user_service: FromDishka[UserService],
    ) -> list[UserResponseSchema]:
        """Получить список пользователей с фильтрацией."""
        actor = cast("CustomUser", await self.request.auser())
        users = await user_service.list_users(actor, parsed_query)
        return [UserResponseSchema.model_validate(user) for user in users]


@final
class UserDetailController(ApiController):
    """Контроллер конкретного пользователя: смена пароля закрыта, роль — через сервис."""

    csrf_exempt = False
    auth = (CMSSessionAsyncAuth(),)

    @inject
    async def get(
        self,
        parsed_path: Path[UserPathSchema],
        user_service: FromDishka[UserService],
    ) -> UserResponseSchema:
        """Получить пользователя по ID."""
        actor = cast("CustomUser", await self.request.auser())
        user = await user_service.get_by_id(actor, parsed_path.user_id)
        return UserResponseSchema.model_validate(user)

    @inject
    async def patch(
        self,
        parsed_path: Path[UserPathSchema],
        parsed_body: Body[UserUpdateRoleSchema],
        account_admin_service: FromDishka[AccountAdminService],
    ) -> UserResponseSchema:
        """Изменить роль через ту же серверную политику, что и Django admin."""
        actor = cast("CustomUser", await self.request.auser())
        user = await sync_to_async(account_admin_service.update_role, thread_sensitive=True)(
            actor, parsed_path.user_id, parsed_body.role
        )
        return UserResponseSchema.model_validate(user)
