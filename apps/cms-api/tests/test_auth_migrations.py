import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
def test_employee_migrations_upgrade_and_rollback_preserve_legacy_user():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous_users = ("users", "0003_customuser_role_customuser_uid")
    previous = [("accounts", None), previous_users]

    def migrate(targets):
        return MigrationExecutor(connection).migrate(targets).apps

    try:
        migrate(previous)
        old_users = MigrationExecutor(connection).loader.project_state([previous_users]).apps
        member = old_users.get_model("users", "CustomUser").objects.create(username="legacy", role="member")

        updated_users = migrate(latest).get_model("users", "CustomUser")
        with pytest.raises(IntegrityError), transaction.atomic():
            updated_users.objects.filter(pk=member.pk).update(role="invalid")

        migrate(previous)
        old_users = MigrationExecutor(connection).loader.project_state([previous_users]).apps
        restored = old_users.get_model("users", "CustomUser").objects.get(pk=member.pk)
        assert (restored.uid, restored.role) == (member.uid, "member")

        migrated = migrate(latest).get_model("users", "CustomUser").objects.get(pk=member.pk)
        assert (migrated.uid, migrated.role) == (member.uid, "member")
    finally:
        migrate(latest)


@pytest.mark.django_db(transaction=True)
def test_username_migration_scrubs_telegram_id_only_for_bound_identity():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous = [("accounts", "0001_initial"), ("users", "0005_customuser_users_customuser_valid_role")]

    def migrate(targets):
        return MigrationExecutor(connection).migrate(targets).apps

    try:
        apps = migrate(previous)
        old_users = apps.get_model("users", "CustomUser")
        identities = apps.get_model("accounts", "ProviderIdentity")
        staff = old_users.objects.create(username="tg-123456789", role="author", is_active=True)
        identities.objects.create(
            provider="telegram",
            subject="telegram-sub-1",
            issuer="https://oauth.telegram.org",
            telegram_id=123456789,
            user=staff,
            name="Аня",
            preferred_username="anya",
        )
        unrelated = old_users.objects.create(username="tg-999999999", role="author", is_active=True)

        migrated_users = migrate(latest).get_model("users", "CustomUser")
        renamed = migrated_users.objects.get(pk=staff.pk)
        assert renamed.username.startswith("staff-")
        assert "123456789" not in renamed.username
        # Без привязки Identity совпадение по шаблону не трогаем.
        assert migrated_users.objects.get(pk=unrelated.pk).username == "tg-999999999"
    finally:
        migrate(latest)
