from dataclasses import dataclass

_NOT_FOR_PRODUCTION = "This is not recommended for production use!"
_CUSTOM_TEXT = (
    "Using a custom branch for certora-cli is not recommended. "
    "Ensure you know what you are doing!"
)

_RELEASES: dict[str, tuple[str, tuple[str, str] | None]] = {
    "stable": ("certora-cli", None),
    "beta": (
        "certora-cli-beta",
        (
            "Beta CLI Release",
            f"Using the beta version of certora-cli. {_NOT_FOR_PRODUCTION}",
        ),
    ),
    "alpha": (
        "certora-cli-alpha-master",
        (
            "Alpha CLI Release",
            f"Using the alpha version of certora-cli. {_NOT_FOR_PRODUCTION}",
        ),
    ),
}


@dataclass(frozen=True, slots=True)
class CliPackage:
    """The `certora-cli` package to install.

    Attributes:
        name: The package name with the version, for `uv tool install`.
        warning: The title and the text of a warning annotation, or None.
    """

    name: str
    warning: tuple[str, str] | None


def cli_package(release: str, version: str) -> CliPackage:
    """Pick the package of the `cli-release` input, as `action.yml:373-393` does.

    Args:
        release: The `cli-release` input.
        version: The `cli-version` input. An empty value means the latest version.

    Returns:
        The package and the warning for a release that is not `stable`.
    """
    name, warning = _RELEASES.get(
        release,
        (f"certora-cli-{release}", ("Custom CLI Release", _CUSTOM_TEXT)),
    )
    return CliPackage(f"{name}=={version}" if version else name, warning)


def vyper_package(version: str) -> str:
    """Pick the Vyper package, as `action.yml:395-412` does.

    Args:
        version: The `vyper-version` input.

    Returns:
        `vyper` for the version `latest`, otherwise `vyper==<version>`.
    """
    return "vyper" if version == "latest" else f"vyper=={version}"
