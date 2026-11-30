class DomainError(Exception):
    """Нарушение бизнес-инварианта."""


class ApplicationError(Exception):
    """Сценарий не может завершиться при текущем состоянии ресурсов."""
