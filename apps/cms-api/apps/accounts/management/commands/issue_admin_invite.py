"""Первичный доступ администратора: приглашение с ролью admin (Q6, AC-8)."""

from argparse import ArgumentParser
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.ports import SystemClock
from apps.accounts.services import InvitationService
from apps.users.models import CustomUser
from config.runtime import get_settings

_MIN_TTL = 60


class Command(BaseCommand):
    """Создать приглашение с ролью admin; OIDC-flow завершает оператор."""

    help = "Выдаёт одноразовое приглашение с ролью admin (issuer=system, аудит)."

    def add_arguments(self, parser: ArgumentParser) -> None:
        """Опциональный срок действия приглашения."""
        parser.add_argument("--ttl", type=int, default=None, help="Срок действия в секундах.")

    def handle(self, *args: Any, **options: Any) -> None:
        """Создать приглашение и вывести ссылку оператору один раз."""
        if options["ttl"] is not None and options["ttl"] < _MIN_TTL:
            raise CommandError("--ttl должен быть не менее 60 секунд")
        service = InvitationService(get_settings(), SystemClock())
        invite_url = service.issue_system_invitation(CustomUser.Role.ADMIN, options["ttl"])
        # Ссылка выводится оператору один раз: это и есть момент выдачи raw-токена.
        self.stdout.write(self.style.SUCCESS(invite_url))
