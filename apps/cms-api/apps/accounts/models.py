"""Идентичности сотрудников, приглашения и закрытый бизнес-аудит (ADR 0009 §§ 2, 6)."""

from typing import ClassVar

from django.conf import settings
from django.db import models

from apps.users.models import CustomUser


class ProviderIdentity(models.Model):
    """Проверенная внешняя identity, привязанная к локальному пользователю."""

    class Provider(models.TextChoices):
        TELEGRAM = "telegram", "Telegram"

    provider = models.CharField(max_length=20, choices=Provider.choices)
    #: Строковый ``sub`` из ID token. Ключ входа вместе с provider.
    subject = models.CharField(max_length=255)
    #: Issuer, зафиксированный при привязке; повторно сверяется при каждом входе.
    issuer = models.CharField(max_length=255)
    #: Числовой Telegram ID из scope profile (AUTH-03, адресация уведомлений).
    telegram_id = models.BigIntegerField(unique=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="provider_identity",
    )
    name = models.CharField(max_length=255, blank=True)
    preferred_username = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table: ClassVar[str] = "accounts_provider_identity"
        constraints: ClassVar[list] = [
            models.UniqueConstraint(
                fields=["provider", "subject"],
                name="accounts_identity_provider_subject_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider}:{self.subject}"


class Invitation(models.Model):
    """Одноразовое приглашение; в БД хранится только digest токена."""

    token_digest = models.CharField(max_length=64, unique=True, editable=False)
    role = models.CharField(max_length=20, choices=CustomUser.Role.choices)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="issued_invitations",
    )
    #: Первичный админ создаётся операцией развёртывания без пользователя-issuer.
    issued_by_system = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    consumed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="consumed_invitations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table: ClassVar[str] = "accounts_invitation"
        indexes: ClassVar[list] = [models.Index(fields=["expires_at"], name="acct_invite_expires_idx")]

    def __str__(self) -> str:
        return f"invitation:{self.pk}:{self.role}"


class AuditEvent(models.Model):
    """Закрытый бизнес-аудит: только безопасные категории и связи, без private payload."""

    class Category(models.TextChoices):
        INVITE_ISSUED = "invite_issued", "Приглашение выдано"
        INVITE_REVOKED = "invite_revoked", "Приглашение отозвано"
        INVITE_CONSUMED = "invite_consumed", "Приглашение погашено"
        LOGIN_SUCCESS = "login_success", "Успешный вход"
        LOGIN_FAILED = "login_failed", "Отказ во входе"
        ROLE_CHANGED = "role_changed", "Смена роли"
        ACCOUNT_DEACTIVATED = "account_deactivated", "Деактивация"
        ACTION_DENIED = "action_denied", "Запрет критичного действия"

    category = models.CharField(max_length=32, choices=Category.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="auth_audit_actor",
    )
    subject_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="auth_audit_subject",
    )
    invitation = models.ForeignKey(
        Invitation,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    request_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table: ClassVar[str] = "accounts_audit_event"
        indexes: ClassVar[list] = [models.Index(fields=["created_at"], name="acct_audit_created_idx")]

    def __str__(self) -> str:
        return f"audit:{self.category}:{self.pk}"
