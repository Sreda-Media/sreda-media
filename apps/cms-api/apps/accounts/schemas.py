"""Транспортные DTO auth-контракта (спека § 5)."""

import uuid
from typing import Annotated, Literal, final

import pydantic

from apps.users.models import CustomUser

Role = Literal["member", "author", "trusted_author", "editor", "observer", "admin"]
InvitableRole = Literal["author", "trusted_author", "editor", "observer", "admin"]


@final
class InvitationCreateSchema(pydantic.BaseModel):
    """Тело запроса на выдачу приглашения."""

    role: InvitableRole
    ttl_seconds: Annotated[int, pydantic.Field(ge=60, le=2_592_000)] | None = None


@final
class InvitationResponseSchema(pydantic.BaseModel):
    """Ответ с одноразовой ссылкой; raw-токен возвращается только здесь."""

    invite_url: str


@final
class TelegramStartSchema(pydantic.BaseModel):
    """Тело запроса начала входа; приглашение опционально."""

    invitation_token: str | None = None
    next: Annotated[str, pydantic.Field(max_length=1024)] | None = None
    retry: bool = False


@final
class TelegramStartResponseSchema(pydantic.BaseModel):
    """URL для top-level перехода браузера."""

    authorization_url: str


@final
class TelegramCallbackQuerySchema(pydantic.BaseModel):
    """Query от Telegram: успех или отказ провайдера."""

    code: str | None = None
    state: str | None = None
    error: str | None = None
    error_description: str | None = None


@final
class MeSchema(pydantic.BaseModel):
    """Публичный профиль текущего сотрудника."""

    uid: uuid.UUID
    name: str
    role: Role
    is_active: bool


@final
class NoContentSchema(pydantic.BaseModel):
    """Пустое тело для ответов без содержимого."""

    model_config = pydantic.ConfigDict(extra="forbid")


def role_values() -> tuple[str, ...]:
    """Допустимые роли для серверной проверки."""
    return tuple(CustomUser.Role.values)
