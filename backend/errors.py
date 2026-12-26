"""Business errors suitable for future CLI and API adapters."""


class ServiceError(Exception):
    """Base class for expected service failures."""


class InvalidInput(ServiceError):
    """A request violated a validation or business rule."""


class InvalidStatus(InvalidInput):
    """Unknown application status."""


class ApplicationNotFound(ServiceError):
    """The requested application is unavailable to this user."""


class UserNotFound(ServiceError):
    """The requested user does not exist."""


class UnauthorizedAccess(ServiceError):
    """The request is outside the current user's scope."""


class DuplicateApplication(InvalidInput):
    """An application with the same company and role may already exist."""


class DatabaseOperationFailure(ServiceError):
    """The database could not complete the operation."""
