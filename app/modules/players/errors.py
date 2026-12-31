from datetime import datetime


class Error(Exception):
    """Base players module error."""


class ValidationError(Error):
    """Raised when the input is invalid."""


class CompetitiveCooldownError(Error):
    def __init__(self, available_at: datetime) -> None:
        self.available_at = available_at
        super().__init__(f"Competitive mode can be changed again on {available_at:%Y-%m-%d at %H:%M:%S UTC}.")


class NotFoundError(Error):
    """Raised when a player does not exist."""


class DuplicateUsernameError(Error):
    """Raised when a username is already taken."""


class AuthenticationError(Error):
    """Raised when a credential check fails."""


class SetupAlreadyCompletedError(Error):
    """Raised when initial admin setup has already been completed."""
