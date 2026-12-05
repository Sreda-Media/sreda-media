"""RBAC + объектные проверки по связям (спека § 1, PLAN-07, ADR 0009 § 5)."""

from collections.abc import Iterable
from dataclasses import dataclass

from apps.users.models import CustomUser

STAFF_ROLES = frozenset(
    {
        CustomUser.Role.AUTHOR,
        CustomUser.Role.TRUSTED_AUTHOR,
        CustomUser.Role.EDITOR,
        CustomUser.Role.OBSERVER,
        CustomUser.Role.ADMIN,
    }
)

#: Матрица приглашений Q1: кто какую роль может выдать.
INVITABLE_ROLES: dict[str, frozenset[str]] = {
    CustomUser.Role.ADMIN: frozenset(
        {
            CustomUser.Role.AUTHOR,
            CustomUser.Role.TRUSTED_AUTHOR,
            CustomUser.Role.EDITOR,
            CustomUser.Role.OBSERVER,
            CustomUser.Role.ADMIN,
        }
    ),
    CustomUser.Role.EDITOR: frozenset(
        {
            CustomUser.Role.AUTHOR,
            CustomUser.Role.TRUSTED_AUTHOR,
            CustomUser.Role.OBSERVER,
        }
    ),
}


def is_staff(actor: CustomUser) -> bool:
    """Активный сотрудник с ролью из PRD; legacy ``member`` доступа не даёт."""
    return bool(actor.is_authenticated and actor.is_active and actor.role in STAFF_ROLES)


def can_issue_invitation(actor: CustomUser, target_role: str) -> bool:
    """Проверить пару «кто приглашает → какую роль» (AC-5)."""
    return is_staff(actor) and target_role in INVITABLE_ROLES.get(actor.role, frozenset())


def can_manage_accounts(actor: CustomUser) -> bool:
    """AUTH-04: управлять учётками может только admin."""
    return is_staff(actor) and actor.role == CustomUser.Role.ADMIN


def can_edit_plan(actor: CustomUser) -> bool:
    """Редакционные действия над всем планом доступны editor, но не admin."""
    return is_staff(actor) and actor.role == CustomUser.Role.EDITOR


def can_read_plan(actor: CustomUser) -> bool:
    """Наблюдатель читает план; admin управляет учётками, не редактурой."""
    return is_staff(actor) and actor.role in {
        CustomUser.Role.AUTHOR,
        CustomUser.Role.TRUSTED_AUTHOR,
        CustomUser.Role.EDITOR,
        CustomUser.Role.OBSERVER,
    }


@dataclass(frozen=True, slots=True)
class MaterialRelation:
    """Контракт стыковки с контент-слайсом (спека § 8).

    До готовности `Content` политика проверяется на этом фиктивном контракте.
    """

    responsible_id: int | None
    coauthor_ids: frozenset[int]

    @classmethod
    def build(cls, responsible_id: int | None, coauthor_ids: Iterable[int]) -> MaterialRelation:
        """Собрать неизменяемое описание связей материала."""
        return cls(responsible_id=responsible_id, coauthor_ids=frozenset(coauthor_ids))


def is_own_material(actor: CustomUser, relation: MaterialRelation) -> bool:
    """«Свой материал» = ответственный или соавтор (PLAN-07, AC-7)."""
    if not is_staff(actor):
        return False
    return relation.responsible_id == actor.pk or actor.pk in relation.coauthor_ids


def is_material_visible(actor: CustomUser, relation: MaterialRelation) -> bool:
    """Видимость одинакова в списке, поиске и деталях (AC-5, AC-7)."""
    if not is_staff(actor):
        return False
    if actor.role in {CustomUser.Role.EDITOR, CustomUser.Role.OBSERVER}:
        return True
    if actor.role in {CustomUser.Role.AUTHOR, CustomUser.Role.TRUSTED_AUTHOR}:
        return is_own_material(actor, relation)
    # admin не получает неявных редакционных прав
    return False


def can_mutate_material(actor: CustomUser, relation: MaterialRelation) -> bool:
    """Авторские правки и переходы статуса — только по своим связям."""
    if not is_staff(actor):
        return False
    if actor.role == CustomUser.Role.EDITOR:
        return True
    if actor.role in {CustomUser.Role.AUTHOR, CustomUser.Role.TRUSTED_AUTHOR}:
        return is_own_material(actor, relation)
    return False


def can_approve_material(actor: CustomUser) -> bool:
    """Одобрение остаётся действием редактора (AC-7)."""
    return is_staff(actor) and actor.role == CustomUser.Role.EDITOR
