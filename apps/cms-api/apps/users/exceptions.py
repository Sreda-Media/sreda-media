from apps.core.exceptions import ApplicationError, DomainError


class UsernameAlreadyExistsError(DomainError):
    """Имя пользователя уже занято."""


class RoleAssignmentForbiddenError(DomainError):
    """Запрошенную роль нельзя назначить."""


class UserNotFoundError(ApplicationError):
    """Сценарий требует существующего пользователя."""
