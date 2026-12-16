import pytest

from certora_run_action.packages import cli_package, vyper_package

CUSTOM_TEXT = (
    "Using a custom branch for certora-cli is not recommended. "
    "Ensure you know what you are doing!"
)
NOT_FOR_PRODUCTION = "This is not recommended for production use!"


@pytest.mark.parametrize(
    ("release", "version", "name", "warning"),
    [
        ("stable", "", "certora-cli", None),
        ("stable", "8.1.0", "certora-cli==8.1.0", None),
        (
            "beta",
            "",
            "certora-cli-beta",
            (
                "Beta CLI Release",
                f"Using the beta version of certora-cli. {NOT_FOR_PRODUCTION}",
            ),
        ),
        (
            "alpha",
            "1.0",
            "certora-cli-alpha-master==1.0",
            (
                "Alpha CLI Release",
                f"Using the alpha version of certora-cli. {NOT_FOR_PRODUCTION}",
            ),
        ),
        (
            "my-branch",
            "",
            "certora-cli-my-branch",
            (
                "Custom CLI Release",
                CUSTOM_TEXT,
            ),
        ),
    ],
)
def test_cli_package(
    release: str, version: str, name: str, warning: tuple[str, str] | None
) -> None:
    package = cli_package(release, version)
    assert package.name == name
    assert package.warning == warning


def test_vyper_package() -> None:
    assert vyper_package("latest") == "vyper"
    assert vyper_package("0.4.0") == "vyper==0.4.0"
