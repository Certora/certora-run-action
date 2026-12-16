import re
from pathlib import Path

from certora_run_action.settings import CancelInputs, Inputs

ROOT = Path(__file__).parent.parent


def _steps(path: Path) -> list[str]:
    return path.read_text().split("\n    - name: ")[1:]


def _names(step: str, prefix: str) -> set[str]:
    return set(re.findall(rf"^ +{prefix}([A-Z_]+):", step, re.MULTILINE))


def _fields(model: type) -> set[str]:
    return {name.upper() for name in model.model_fields}


def test_python_steps_set_every_input() -> None:
    steps = [s for s in _steps(ROOT / "action.yml") if "INPUT_" in s]
    assert len(steps) == 1
    assert all(_names(s, "INPUT_") == _fields(Inputs) | {"GITHUB_TOKEN"} for s in steps)
    (cancel,) = [s for s in _steps(ROOT / "api" / "action.yml") if "INPUT_" in s]
    assert _names(cancel, "INPUT_") == _fields(CancelInputs)


def test_one_step_runs_the_action_and_only_group_id_is_read() -> None:
    text = (ROOT / "action.yml").read_text()
    (step,) = [s for s in _steps(ROOT / "action.yml") if "certora-run-action " in s]
    assert step.startswith("Certora Run")
    # The Python step and the dependency audit step.
    assert text.count(" run: ") == 2
    reads = set(re.findall(r"steps\.([\w-]+)\.outputs\.([\w-]+)", text))
    assert reads == {("uv", "uv-path"), ("run", "group_id")}


def test_steps_run_in_this_order() -> None:
    names = [s.splitlines()[0] for s in _steps(ROOT / "action.yml")]
    assert names == [
        "Install uv",
        "Check the action dependencies for known vulnerabilities",
        "Cache Solidity Binaries",
        "Install Java",
        "Install rust for solana",
        "Certora Run",
        "Upload Logs",
    ]


def test_each_input_takes_its_own_value() -> None:
    text = (ROOT / "action.yml").read_text() + (ROOT / "api/action.yml").read_text()
    pairs = re.findall(r"INPUT_(\w+): \$\{\{ inputs\.([\w-]+) \}\}", text)
    assert pairs
    assert all(name.lower() == value.replace("-", "_") for name, value in pairs)


def test_run_blocks_do_not_use_expressions() -> None:
    for path in (ROOT / "action.yml", ROOT / "api" / "action.yml"):
        blocks = re.findall(
            r"^ +run: (.*(?:\n(?: {8,}.*)?)*)", path.read_text(), re.MULTILINE
        )
        assert blocks
        assert all("${{" not in block for block in blocks)


def test_setup_uv_keeps_uv_off_the_path() -> None:
    for path in (ROOT / "action.yml", ROOT / "api" / "action.yml"):
        (step,) = [s for s in _steps(path) if "astral-sh/setup-uv" in s]
        assert 'UV_NO_MODIFY_PATH: "1"' in step
        assert "id: uv" in step
        python_steps = [s for s in _steps(path) if "certora-run-action " in s]
        assert python_steps
        assert all(
            "UV_PATH: ${{ steps.uv.outputs.uv-path }}" in s for s in python_steps
        )


def test_no_fixed_paths_remain() -> None:
    files = [ROOT / "action.yml", ROOT / "api" / "action.yml"]
    files += (ROOT / "src").rglob("*.py")
    for path in files:
        text = path.read_text()
        assert "/opt/solc-bin" not in text
        assert "/tmp/certora-logs" not in text  # noqa: S108 The old path.


def test_solc_cache_restores_only_the_same_platform() -> None:
    (step,) = [s for s in _steps(ROOT / "action.yml") if "actions/cache" in s]
    assert "solc-bin-${{ runner.os }}-${{ runner.arch }}-\n" in step
    assert "solc-bin\n" not in step


def test_both_action_files_pin_the_same_uv_version() -> None:
    versions = set()
    for path in (ROOT / "action.yml", ROOT / "api" / "action.yml"):
        (step,) = [s for s in _steps(path) if "astral-sh/setup-uv" in s]
        found = re.findall(r'^ +version: "(\d+\.\d+\.\d+)"$', step, re.MULTILINE)
        assert len(found) == 1
        versions.update(found)
    assert len(versions) == 1
