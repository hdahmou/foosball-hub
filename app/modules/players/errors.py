class Error(Exception):
    """Base players module error."""


class ValidationError(Error):
    """Raised when the input is invalid."""


class NotFoundError(Error):
    """Raised when a player does not exist."""


class DuplicateUsernameError(Error):
    """Raised when a username is already taken."""


class AuthenticationError(Error):
    """Raised when a credential check fails."""
