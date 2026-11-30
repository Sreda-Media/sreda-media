from http import HTTPStatus
from typing import final

from django.http import HttpResponse
from dmr import (
    Body,
    CookieSpec,
    Headers,
    HeaderSpec,
    NewCookie,
    NewHeader,
    Path,
    Query,
    ResponseSpec,
    modify,
    validate,
)
from dmr_dishka import FromDishka, inject

from apps.users.schemas import (
    ClientHeadersSchema,
    UserCreateSchema,
    UserFilterQuerySchema,
    UserPathSchema,
    UserResponseSchema,
    UserUpdatePasswordSchema,
    UserUpdateRoleSchema,
)
from apps.users.services import UserService
from config.api_controller import COMMON_PROBLEMS, ApiController, problem_spec


@final
class UserCollectionController(ApiController):
    """Контроллер для списка и создания пользователей."""

    # 1. Пример RAW ENDPOINT с Query, Headers и @modify
    @modify(
        status_code=HTTPStatus.OK,
        # Статический заголовок, который всегда добавляется к ответу
        headers={"X-API-Resource": NewHeader(value="users-collection")},
    )
    @inject
    async def get(
        self,
        parsed_query: Query[UserFilterQuerySchema],
        parsed_headers: Headers[ClientHeadersSchema],
        user_service: FromDishka[UserService],
    ) -> list[UserResponseSchema]:
        """Получить список пользователей с фильтрацией."""
        users = await user_service.list_users(parsed_query)
        return [UserResponseSchema.model_validate(user) for user in users]

    # 2. Пример REAL ENDPOINT с @validate, динамическими заголовками и куками
    @validate(
        ResponseSpec(
            UserResponseSchema,
            status_code=HTTPStatus.CREATED,
            headers={
                "X-User-UID": HeaderSpec(required=True),
                "X-Admin-Created": HeaderSpec(required=False),
            },
            cookies={
                "last_registered_role": CookieSpec(max_age=3600, required=True),
            },
        ),
        *COMMON_PROBLEMS,
        problem_spec(HTTPStatus.CONFLICT),
    )
    @inject
    async def post(
        self,
        parsed_body: Body[UserCreateSchema],
        user_service: FromDishka[UserService],
    ) -> HttpResponse:
        """Создать пользователя и выставить динамические заголовки и куки."""
        user = await user_service.create_user(parsed_body)
        response_data = UserResponseSchema.model_validate(user)

        # Формируем динамические заголовки
        headers: dict[str, str] = {"X-User-UID": str(user.uid)}
        if user.role == "admin":
            headers["X-Admin-Created"] = "true"

        # Формируем куки
        cookies: dict[str, NewCookie] = {
            "last_registered_role": NewCookie(value=user.role, max_age=3600),
        }

        return self.to_response(
            response_data,
            status_code=HTTPStatus.CREATED,
            headers=headers,
            cookies=cookies,
        )


@final
class UserDetailController(ApiController):
    """Контроллер для работы с конкретным пользователем по ID."""

    @inject
    async def get(
        self,
        parsed_path: Path[UserPathSchema],
        user_service: FromDishka[UserService],
    ) -> UserResponseSchema:
        """Получить пользователя по ID."""
        user = await user_service.get_by_id(parsed_path.user_id)
        return UserResponseSchema.model_validate(user)

    @inject
    async def patch(
        self,
        parsed_path: Path[UserPathSchema],
        parsed_body: Body[UserUpdateRoleSchema],
        user_service: FromDishka[UserService],
    ) -> UserResponseSchema:
        """Изменить роль пользователя."""
        user = await user_service.update_role(
            user_id=parsed_path.user_id,
            new_role=parsed_body.role,
        )
        return UserResponseSchema.model_validate(user)

    # 3. Обновление пароля (PUT)
    @inject
    async def put(
        self,
        parsed_path: Path[UserPathSchema],
        parsed_body: Body[UserUpdatePasswordSchema],
        user_service: FromDishka[UserService],
    ) -> UserResponseSchema:
        """Изменить пароль пользователя."""
        user = await user_service.update_password(
            user_id=parsed_path.user_id,
            new_password=parsed_body.password,
        )
        return UserResponseSchema.model_validate(user)
