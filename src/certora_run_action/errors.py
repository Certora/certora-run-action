from dataclasses import dataclass


@dataclass(eq=False)
class ActionError(Exception):
    """Base class of the errors that the command-line entry point reports.

    Attributes:
        message: Text of the error annotation.
        title: Title of the error annotation.
    """

    message: str
    title: str = "Error"

    def __str__(self) -> str:
        """Return the message."""
        return self.message


@dataclass(eq=False)
class InputError(ActionError):
    """An action input or an environment value is missing or not valid."""

    title: str = "Invalid input"


@dataclass(eq=False)
class ApiError(ActionError):
    """A Certora API or GitHub API call failed after the retries."""

    title: str = "API request failed"


@dataclass(eq=False)
class MissingPermissionError(ApiError):
    """GitHub answered 403 and named the permission that the token lacks.

    Attributes:
        permission: Value of the `X-Accepted-GitHub-Permissions` header, for example
            `pull_requests=write; issues=write`.
    """

    permission: str = ""
