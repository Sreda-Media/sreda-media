"""Retention: истёкшие приглашения/аудит и штатные просроченные сессии."""

from datetime import timedelta
from typing import Any

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import AuditEvent, Invitation

_INVITATION_RETENTION_DAYS = 30
_AUDIT_RETENTION_DAYS = 90


class Command(BaseCommand):
    """Очистка по конечной retention (ADR 0009 § 4)."""

    help = "Удаляет погашенные/отозванные приглашения, старый аудит и просроченные сессии."

    def handle(self, *args: Any, **options: Any) -> None:
        """Удалить записи старше retention и очистить просроченные сессии."""
        now = timezone.now()
        invitations, _ = Invitation.objects.filter(
            expires_at__lt=now - timedelta(days=_INVITATION_RETENTION_DAYS)
        ).delete()
        audits, _ = AuditEvent.objects.filter(created_at__lt=now - timedelta(days=_AUDIT_RETENTION_DAYS)).delete()
        call_command("clearsessions", verbosity=0)
        self.stdout.write(self.style.SUCCESS(f"Приглашений: {invitations}, аудита: {audits}"))
