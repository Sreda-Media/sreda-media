"""AC-7 / PLAN-07: RBAC + объектные проверки по связям (фиктивный контракт § 8)."""

import pytest

from apps.accounts.policy import (
    INVITABLE_ROLES,
    MaterialRelation,
    can_approve_material,
    can_edit_plan,
    can_issue_invitation,
    can_manage_accounts,
    can_mutate_material,
    can_read_plan,
    is_material_visible,
    is_own_material,
    is_staff,
)
from apps.users.models import CustomUser


def actor(role: str, pk: int = 1, *, active: bool = True) -> CustomUser:
    return CustomUser(pk=pk, username=f"user-{pk}", role=role, is_active=active)


@pytest.mark.parametrize(
    ("issuer_role", "target_role", "allowed"),
    [
        (CustomUser.Role.ADMIN, CustomUser.Role.ADMIN, True),
        (CustomUser.Role.ADMIN, CustomUser.Role.EDITOR, True),
        (CustomUser.Role.ADMIN, CustomUser.Role.OBSERVER, True),
        (CustomUser.Role.EDITOR, CustomUser.Role.AUTHOR, True),
        (CustomUser.Role.EDITOR, CustomUser.Role.TRUSTED_AUTHOR, True),
        (CustomUser.Role.EDITOR, CustomUser.Role.OBSERVER, True),
        (CustomUser.Role.EDITOR, CustomUser.Role.EDITOR, False),
        (CustomUser.Role.EDITOR, CustomUser.Role.ADMIN, False),
        (CustomUser.Role.OBSERVER, CustomUser.Role.AUTHOR, False),
        (CustomUser.Role.MEMBER, CustomUser.Role.AUTHOR, False),
    ],
)
def test_invitation_matrix(issuer_role, target_role, allowed):
    assert can_issue_invitation(actor(issuer_role), target_role) is allowed
    assert set(INVITABLE_ROLES) == {CustomUser.Role.ADMIN, CustomUser.Role.EDITOR}


def test_ac7_visibility_and_mutation():
    anya, boris, vera = (
        actor(CustomUser.Role.AUTHOR, 1),
        actor(CustomUser.Role.AUTHOR, 2),
        actor(CustomUser.Role.AUTHOR, 3),
    )
    editor = actor(CustomUser.Role.EDITOR, 4)
    observer = actor(CustomUser.Role.OBSERVER, 5)
    admin = actor(CustomUser.Role.ADMIN, 6)
    material = MaterialRelation.build(responsible_id=1, coauthor_ids=[2])

    assert is_own_material(anya, material)
    assert is_own_material(boris, material)
    assert not is_own_material(vera, material)

    for visible in (anya, boris, editor, observer):
        assert is_material_visible(visible, material)
    assert not is_material_visible(vera, material)
    assert not is_material_visible(admin, material)  # без неявных редакционных прав

    assert can_mutate_material(anya, material)
    assert can_mutate_material(boris, material)
    assert can_mutate_material(editor, material)
    assert not can_mutate_material(vera, material)
    assert not can_mutate_material(observer, material)
    assert not can_mutate_material(admin, material)

    assert can_approve_material(editor)
    assert not can_approve_material(anya)

    # После удаления Бориса из соавторов его следующий запрос изменения отклонён.
    without_boris = MaterialRelation.build(responsible_id=1, coauthor_ids=[])
    assert not is_material_visible(boris, without_boris)
    assert not can_mutate_material(boris, without_boris)


def test_deactivated_or_legacy_account_has_no_staff_access():
    material = MaterialRelation.build(responsible_id=1, coauthor_ids=[])
    deactivated = actor(CustomUser.Role.AUTHOR, 1, active=False)
    legacy = actor(CustomUser.Role.MEMBER, 1)
    for user in (deactivated, legacy):
        assert not is_staff(user)
        assert not is_material_visible(user, material)
        assert not can_mutate_material(user, material)


def test_admin_manages_accounts_without_editorial_rights():
    admin = actor(CustomUser.Role.ADMIN)
    assert can_manage_accounts(admin)
    assert not can_edit_plan(admin)
    assert not can_read_plan(admin)
    editor = actor(CustomUser.Role.EDITOR)
    assert can_edit_plan(editor)
    assert not can_manage_accounts(editor)
    observer = actor(CustomUser.Role.OBSERVER)
    assert can_read_plan(observer)
    assert not can_edit_plan(observer)
