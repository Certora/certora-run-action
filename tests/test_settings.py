from typing import TYPE_CHECKING

import pytest
from pydantic import ValidationError

from certora_run_action.settings import Inputs, RunnerEnv
from tests.conftest import SECRET

if TYPE_CHECKING:
    from pytest_mock import MockerFixture


def test_inputs_read_the_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INPUT_CERTORA_KEY", SECRET)
    monkeypatch.setenv("INPUT_CONFIGURATIONS", "a.conf")
    monkeypatch.setenv("INPUT_ECOSYSTEM", "solana")
    inputs = Inputs()  # pyright: ignore[reportCallIssue]
    assert inputs.certora_key is not None
    assert inputs.certora_key.get_secret_value() == SECRET


@pytest.mark.usefixtures("action_env")
def test_inputs_parse_booleans_and_empty_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INPUT_RUN_SERIALLY", "true")
    monkeypatch.setenv("INPUT_USE_HARD_LINKS", "false")
    monkeypatch.setenv("INPUT_DEBUG_LEVEL", "2")
    monkeypatch.setenv("INPUT_VYPER_VERSION", "")
    monkeypatch.setenv("INPUT_WAIT_FOR_RESULTS", "true")
    inputs = Inputs()  # pyright: ignore[reportCallIssue]
    assert inputs.run_serially is True
    assert inputs.wait_for_results is True
    assert inputs.use_hard_links is False
    assert inputs.debug_level == 2
    assert inputs.vyper_version == ""


@pytest.mark.usefixtures("action_env")
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("INPUT_ECOSYSTEM", "cobol"),
        ("INPUT_GH_REVIEW", "sometimes"),
        ("INPUT_GH_REVIEW_JOBS", "some"),
        ("INPUT_DEBUG_LEVEL", "4"),
        ("INPUT_MAX_PARALLEL_COMPILES", "-1"),
        ("INPUT_MAX_PARALLEL_SUBMITS", "0"),
        ("INPUT_MAX_PARALLEL_SUBMITS", "21"),
        ("INPUT_COMPILATION_STEPS_ONLY", "maybe"),
    ],
)
def test_inputs_reject_other_values(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Inputs()  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("action_env")
def test_missing_key_and_solc_versions_load_as_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # `prepare` reports the solc versions with its own annotation.
    monkeypatch.delenv("INPUT_CERTORA_KEY")
    monkeypatch.setenv("INPUT_SOLC_VERSIONS", "")
    inputs = Inputs()  # pyright: ignore[reportCallIssue]
    assert inputs.certora_key is None
    assert inputs.solc_versions == ""
    assert inputs.wait_for_results is False


@pytest.mark.usefixtures("action_env")
def test_runner_env_reads_values_and_secret() -> None:
    env = RunnerEnv()  # pyright: ignore[reportCallIssue]
    assert env.github_output.name == "output"
    assert env.github_token is not None
    assert env.github_token.get_secret_value() == SECRET


@pytest.mark.usefixtures("action_env")
def test_github_token_env_wins_over_the_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INPUT_GITHUB_TOKEN", "from-input")
    token = RunnerEnv().github_token  # pyright: ignore[reportCallIssue]
    assert token is not None
    assert token.get_secret_value() == SECRET
    monkeypatch.delenv("GITHUB_TOKEN")
    token = RunnerEnv().github_token  # pyright: ignore[reportCallIssue]
    assert token is not None
    assert token.get_secret_value() == "from-input"
    # The action passes an unset input as an empty string.
    monkeypatch.setenv("GITHUB_TOKEN", "")
    monkeypatch.setenv("INPUT_GITHUB_TOKEN", "")
    assert RunnerEnv().github_token is None  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize(
    ("compiles", "submits", "run_serially", "expected"),
    [
        (0, 5, False, (0, 5)),
        (4, 20, False, (4, 20)),
        (0, 5, True, (1, 1)),
        (4, 20, True, (1, 1)),
    ],
)
def test_phase_limits(
    compiles: int,
    submits: int,
    run_serially: bool,  # noqa: FBT001 A bool parameter of a parametrized test.
    expected: tuple[int, int],
) -> None:
    inputs = Inputs(
        configurations="a",
        max_parallel_compiles=compiles,
        max_parallel_submits=submits,
        run_serially=run_serially,
    )
    assert (inputs.compile_limit, inputs.submit_limit) == expected


def test_defaults_are_cpu_count_and_five(mocker: MockerFixture) -> None:
    mocker.patch("certora_run_action.settings.os.cpu_count", return_value=4)
    inputs = Inputs(configurations="a")
    assert (inputs.compile_limit, inputs.submit_limit) == (4, 5)


@pytest.mark.usefixtures("action_env")
def test_run_url_is_built_from_the_runner_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = RunnerEnv()  # pyright: ignore[reportCallIssue]
    assert env.run_url == "https://github.com/Certora/example/actions/runs/42"
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://ghe.example")
    env = RunnerEnv()  # pyright: ignore[reportCallIssue]
    assert env.run_url == "https://ghe.example/Certora/example/actions/runs/42"
