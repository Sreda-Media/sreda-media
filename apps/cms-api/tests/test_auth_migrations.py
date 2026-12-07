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
