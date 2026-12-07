import uuid
from typing import ClassVar

from django.contrib.auth.models import AbstractUser
from django.db import models

#: Роли PRD § 4. Держим кортеж на уровне модуля: он используется и в choices,
#: и в DB-ограничении, чтобы валидация не расходилась с базой.
ROLE_VALUES = ("member", "author", "trusted_author", "editor", "observer", "admin")


# Create your models here.
class CustomUser(AbstractUser):
    """
    Кастомная модель пользователя.

    На этапе старта наследует все стандартные поля AbstractUser (username, email, password и т.д.).
    Дополнительно добавляет публичный идентификатор ``uid`` и доменную роль ``role``.
    """

    class Role(models.TextChoices):
        """Доменные роли пользователя (PRD § 4, AUTH-04).

        ``MEMBER`` оставлен как legacy-значение донорской модели: до явного
        сопоставления с сотрудником оно не даёт CMS-доступа (спецификация
        auth-telegram-oidc.md § 4).
        """

        MEMBER = "member", "Участник (legacy)"
        AUTHOR = "author", "Автор"
        TRUSTED_AUTHOR = "trusted_author", "Доверенный автор"
        EDITOR = "editor", "Редактор"
        OBSERVER = "observer", "Наблюдатель"
        ADMIN = "admin", "Администратор"

    uid = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        verbose_name="UID",
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.MEMBER,
        verbose_name="роль",
    )

    class Meta:
        db_table: ClassVar[str] = "users"
        constraints: ClassVar[list] = [
            models.CheckConstraint(
                condition=models.Q(role__in=ROLE_VALUES),
                name="users_customuser_valid_role",
            ),
        ]
