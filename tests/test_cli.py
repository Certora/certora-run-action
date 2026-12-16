import httpx2
import pytest

from certora_run_action import cli
from certora_run_action.cli import main
from tests.conftest import SECRET


def test_unknown_command_exits_with_usage_error() -> None:
    with pytest.raises(SystemExit):
        main(["other"])


@pytest.mark.usefixtures("action_env")
def test_cancel_with_a_bad_command_is_an_input_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("INPUT_CERTORA_COMMAND", "cancel")
    assert main(["cancel"]) == 1
    assert "::error title=Invalid input::" in capsys.readouterr().out


@pytest.mark.usefixtures("action_env")
def test_each_validation_error_is_an_annotation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("INPUT_GH_REVIEW", "sometimes")
    monkeypatch.setenv("INPUT_ECOSYSTEM", "cobol")
    assert main(["run"]) == 1
    lines = [
        line
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("::error")
    ]
    assert len(lines) == 2
    assert all(line.startswith("::error title=Invalid input::") for line in lines)


@pytest.mark.usefixtures("action_env")
def test_action_error_becomes_an_annotation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("INPUT_SERVER", "other")
    assert main(["run"]) == 1
    assert (
        "::error title=Invalid input::Unknown server 'other'" in capsys.readouterr().out
    )


@pytest.mark.usefixtures("action_env")
def test_secret_never_appears_in_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("INPUT_DEBUG_LEVEL", "9")
    monkeypatch.setenv("INPUT_GH_REVIEW", "sometimes")
    assert main(["run"]) == 1
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err


def test_missing_runner_env_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("INPUT_CERTORA_COMMAND", "cancel")
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    assert main(["cancel"]) == 1
    assert "::error title=Invalid input::" in capsys.readouterr().out


@pytest.mark.usefixtures("action_env")
def test_transport_error_is_a_network_error_annotation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    request = httpx2.Request(
        "GET",
        "https://api.github.com/repos/x/pulls/1?access_token=QUERYSECRET",
        headers={"Authorization": "Bearer HEADERSECRET"},
    )

    async def fail(*_: object) -> None:
        msg = "HEADERSECRET"
        raise httpx2.ConnectError(msg, request=request)

    monkeypatch.setattr(cli.run, "prepare", fail)
    assert main(["run"]) == 1
    captured = capsys.readouterr()
    assert (
        "::error title=Network error::The request to "
        "https://api.github.com/repos/x/pulls/1 failed after the retries."
    ) in captured.out
    assert "QUERYSECRET" not in captured.out + captured.err
    assert "HEADERSECRET" not in captured.out + captured.err
