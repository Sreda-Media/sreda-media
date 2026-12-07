"""Доменные ошибки приложения accounts (ADR 0018: без HTTP-кодов)."""

from apps.core.exceptions import ApplicationError, DomainError


class InvalidAuthFlowError(ApplicationError):
    """Попытка входа отсутствует, просрочена, повторно использована или чужой сессии."""


class ProviderDeniedError(ApplicationError):
    """Пользователь или провайдер отклонили авторизацию."""


class ProviderUnavailableError(ApplicationError):
    """Провайдер временно недоступен или обмен кода не удался."""


class IdentityVerificationError(ApplicationError):
    """Identity не прошла проверку подписи или claims."""


class InvitationGoneError(ApplicationError):
    """Приглашение ранее выдано, но больше недействительно (срок, отзыв, расходование)."""


class InvitationRequiredError(DomainError):
    """Неизвестной identity без действующего приглашения доступ в CMS закрыт."""


class RoleAssignmentForbiddenError(DomainError):
    """Issuer не имеет права выдать запрошенную роль."""


class AccountDeactivatedError(DomainError):
    """Учётная запись деактивирована."""


class IdentityConflictError(DomainError):
    """Конфликт привязок: автоматическое объединение аккаунтов запрещено."""


class ThrottleUnavailableError(ApplicationError):
    """Хранилище счётчиков входа временно недоступно."""
