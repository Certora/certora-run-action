import tomllib
from pathlib import Path

import certora_run_action


def test_version_matches_pyproject() -> None:
    pyproject = tomllib.loads(
        (Path(__file__).parent.parent / "pyproject.toml").read_text()
    )
    assert certora_run_action.__version__ == pyproject["project"]["version"]
