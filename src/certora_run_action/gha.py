import secrets
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

log = structlog.get_logger(__name__)


def _escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value: str) -> str:
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def _annotate(level: str, message: str, title: str | None) -> None:
    properties = f" title={_escape_property(title)}" if title else ""
    print(f"::{level}{properties}::{_escape_data(message)}")
    fields = {"title": title} if title else {}
    getattr(log, level)(message, **fields)


@contextmanager
def group(name: str) -> Iterator[None]:
    """Fold the log lines of a block under a title.

    Args:
        name: The title of the group.
    """
    print(f"::group::{name}")
    try:
        yield
    finally:
        print("::endgroup::")


def append_text(path: Path, text: str) -> None:
    """Append text to a file.

    Args:
        path: The file. The call creates it if it does not exist.
        text: The text.
    """
    with path.open("a", encoding="utf-8") as file:
        file.write(text)


@dataclass(frozen=True, slots=True)
class Runtime:
    """The files and the annotations of the GitHub Actions runner.

    Attributes:
        output_file: The `GITHUB_OUTPUT` file.
        env_file: The `GITHUB_ENV` file.
    """

    output_file: Path
    env_file: Path

    def set_output(self, name: str, value: str) -> None:
        """Append a step output.

        Args:
            name: Name of the output.
            value: Value of the output.
        """
        self._append_pair(self.output_file, name, value)

    def export(self, name: str, value: str) -> None:
        """Append an environment variable for the later steps.

        Args:
            name: Name of the variable.
            value: Value of the variable.
        """
        self._append_pair(self.env_file, name, value)

    @staticmethod
    def error(message: str, title: str | None = None) -> None:
        """Print an error annotation and log it.

        Args:
            message: Text of the annotation.
            title: Title of the annotation.
        """
        _annotate("error", message, title)

    @staticmethod
    def warning(message: str, title: str | None = None) -> None:
        """Print a warning annotation and log it.

        Args:
            message: Text of the annotation.
            title: Title of the annotation.
        """
        _annotate("warning", message, title)

    @staticmethod
    def _append_pair(file: Path, name: str, value: str) -> None:
        if "\n" in value or "\r" in value:
            delimiter = f"ghadelimiter_{secrets.token_hex(16)}"
            append_text(file, f"{name}<<{delimiter}\n{value}\n{delimiter}\n")
        else:
            append_text(file, f"{name}={value}\n")
