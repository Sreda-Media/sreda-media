"""DTO прототипных маршрутов управления пользователями (парольные flow закрыты)."""

import uuid
from typing import Annotated, ClassVar, Literal, final

import pydantic

#: Доменные роли пользователя (PRD § 4). Держим в одном месте со схемами модели.
Role = Literal["member", "author", "trusted_author", "editor", "observer", "admin"]

#: Роли, которые клиент может прислать в теле запроса.
#: ``superroot`` валидно как payload, но запрещено серверной политикой (AC-5).
RequestedRole = Literal["member", "author", "trusted_author", "editor", "observer", "admin", "superroot"]


@final
class UserPathSchema(pydantic.BaseModel):
    """Path-параметры эндпоинта конкретного пользователя."""

    user_id: Annotated[int, pydantic.Field(gt=0)]


@final
class UserFilterQuerySchema(pydantic.BaseModel):
    """Query-параметры фильтрации списка пользователей."""

    __dmr_force_list__: ClassVar[frozenset[str]] = frozenset(("usernames", "roles"))
    __dmr_cast_null__: ClassVar[frozenset[str]] = frozenset(("search",))

    usernames: list[str] = pydantic.Field(default_factory=list)
    roles: list[Role] = pydantic.Field(default_factory=list)
    search: str | None = None
    limit: Annotated[int, pydantic.Field(ge=1, le=100)] = 20


@final
class ClientHeadersSchema(pydantic.BaseModel):
    """Входящие HTTP-заголовки клиента."""

    x_client_version: str = pydantic.Field(alias="X-Client-Version", default="1.0.0")


@final
class UserUpdateRoleSchema(pydantic.BaseModel):
    """Тело запроса на смену роли."""

    role: RequestedRole


@final
class UserResponseSchema(pydantic.BaseModel):
    """Выходная схема пользователя."""

    model_config = pydantic.ConfigDict(from_attributes=True)

    id: int
    uid: uuid.UUID
    username: str
    email: pydantic.EmailStr | None = None
    role: Role

    @pydantic.field_validator("email", mode="before")
    @classmethod
    def _empty_email_to_none(cls, value: object) -> object:
        """Django хранит пустой email как '', а EmailStr хочет None."""
        return None if value == "" else value
