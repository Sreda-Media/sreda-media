"""Убрать числовой Telegram ID из доменного username (ADR 0009 § 1)."""

import uuid

from django.db import migrations


def _scrub_provider_ids(apps, schema_editor):
    """Переименовать только аккаунты, созданные прежним ``tg-<telegram_id>``."""
    CustomUser = apps.get_model("users", "CustomUser")
    ProviderIdentity = apps.get_model("accounts", "ProviderIdentity")
    for identity in ProviderIdentity.objects.all().iterator():
        legacy_username = f"tg-{identity.telegram_id}"
        CustomUser.objects.filter(pk=identity.user_id, username=legacy_username).update(
            username=f"staff-{uuid.uuid4().hex}"
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(_scrub_provider_ids, migrations.RunPython.noop),
    ]
