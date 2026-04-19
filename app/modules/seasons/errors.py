class Error(Exception):
    """Base seasons module error."""


class ValidationError(Error):
    """Raised when the season input is invalid."""


class NotFoundError(Error):
    """Raised when a season does not exist."""


class NoSeasonError(Error):
    """Raised when a season-scoped operation has no configured season to use."""
