class Error(Exception):
    """Base games module error."""


class NotFoundError(Error):
    """Raised when a game does not exist."""


class InvalidMessageError(Error):
    """Raised when a game payload cannot be processed."""
