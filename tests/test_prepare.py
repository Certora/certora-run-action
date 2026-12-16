import json
import re
from typing import TYPE_CHECKING

import httpx2
import pytest

from certora_run_action.commands.prepare import Prepared, prepare
from certora_run_action.configs import configurations_hash
from certora_run_action.errors import ActionError, InputError
from certora_run_action.settings import Inputs, RunnerEnv
from tests.conftest import FakeProcess

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    from pytest_mock import MockerFixture

    from certora_run_action.gha import Runtime
    from certora_run_action.services import Services
    from tests.conftest import Handler

pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("action_env")]

SHA = "0123456789abcdef0123456789abcdef01234567"
API_KEY = "k" * 69
GROUP_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _read_pairs(path: Path) -> dict[str, str]:
    pairs = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        pairs[name] = value
    return pairs


async def _run_prepare(services: Services, runtime: Runtime) -> Prepared:
    return await prepare(
        Inputs(),  # pyright: ignore[reportCallIssue]
        RunnerEnv(),  # pyright: ignore[reportCallIssue]
        runtime,
        services,
    )


@pytest.fixture
def processes(mocker: MockerFixture) -> list[tuple[str, ...]]:
    """Replace the process start. The list collects the commands."""
    commands: list[tuple[str, ...]] = []

    async def start(*args: str, **_: object) -> FakeProcess:
        commands.append(args)
        return FakeProcess(stdout=f"{SHA}\n".encode() if args[0] == "git" else None)

    mocker.patch("asyncio.create_subprocess_exec", start)
    return commands


def _no_calls(_: httpx2.Request) -> httpx2.Response:
    raise AssertionError


async def test_prepare_pull_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    processes: list[tuple[str, ...]],
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_ACTION_REF", "v1")
    monkeypatch.setenv("INPUT_CERTORA_KEY", API_KEY)
    monkeypatch.setenv("INPUT_CONFIGURATIONS", "b.conf\n# c\na.conf\nb.conf")
    monkeypatch.setenv("INPUT_SOLC_VERSIONS", "0.8.1\n0.7.6")
    monkeypatch.setenv("INPUT_CLI_RELEASE", "beta")
    monkeypatch.setenv("INPUT_CLI_VERSION", "8.1.0")
    monkeypatch.setenv("INPUT_VYPER_VERSION", "latest")
    (tmp_path / "event.json").write_text(
        json.dumps(
            {
                "pull_request": {"number": 7, "head": {"sha": SHA}},
            }
        ),
        encoding="utf-8",
    )
    inputs = Inputs()  # pyright: ignore[reportCallIssue]
    env = RunnerEnv()  # pyright: ignore[reportCallIssue]
    solc_dir = tmp_path / "certora-solc"
    logs_dir = tmp_path / "certora-logs"

    async with services_for(_no_calls) as services:
        prepared = await prepare(inputs, env, runtime, services)

    written = _read_pairs(runtime.env_file)
    outputs = _read_pairs(runtime.output_file)
    group_id = outputs["group_id"]
    assert GROUP_ID.fullmatch(group_id)
    log_dir = logs_dir / group_id
    configurations_file = logs_dir / f"REPORT-{group_id}-configurations"
    expected_hash = configurations_hash(["a.conf", "b.conf"])
    # Only the `CERTORA_*` names reach the later steps of the user.
    assert written == {
        "CERTORA_PR_NUMBER": "7",
        "CERTORA_LOG_DIR": str(log_dir),
        "CERTORA_REPORT_FILE": str(logs_dir / f"REPORT-{group_id}.md"),
        "CERTORA_ACTION_REF": "v1",
        "CERTORA_SUBDOMAIN": "prover",
        "CERTORA_API_SUBDOMAIN": "data-api",
        "CERTORA_CONFIGURATIONS_FILE": str(configurations_file),
        "CERTORA_CONFIGURATIONS_HASH": expected_hash,
    }
    assert prepared.certora_env == written
    assert prepared.commit_sha == SHA
    assert prepared.pr_number == 7
    assert prepared.group_id == group_id
    assert prepared.log_dir == log_dir
    assert prepared.report_file == logs_dir / f"REPORT-{group_id}.md"
    assert prepared.message_suffix == f"GH:Certora/example/{SHA[:12]}"
    assert prepared.config_hash == expected_hash
    assert prepared.cli_package == "certora-cli-beta==8.1.0"
    assert prepared.lines == ["a.conf", "b.conf"]
    assert outputs == {"group_id": group_id}
    assert solc_dir.is_dir()
    assert log_dir.is_dir()
    assert configurations_file.read_text(encoding="utf-8") == "a.conf\nb.conf\n"
    assert processes == [
        ("uv", "tool", "install", "certora-cli-beta==8.1.0"),
        ("uv", "tool", "list"),
        ("uv", "tool", "install", "vyper"),
        ("uv", "tool", "list"),
        ("vyper", "--version"),
    ]
    assert not (tmp_path / ".certora-cache-key").exists()


async def test_prepare_issue_comment_uses_the_api_and_the_job_name_hash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    processes: list[tuple[str, ...]],
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "issue_comment")
    monkeypatch.setenv("INPUT_JOB_NAME_AS_MESSAGE_ID", "true")
    monkeypatch.setenv("INPUT_JOB_NAME", "Verified Rules")
    (tmp_path / "event.json").write_text(
        json.dumps({"issue": {"number": 4, "pull_request": {"url": "u"}}}),
        encoding="utf-8",
    )
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.path)
        return httpx2.Response(200, json={"number": 4, "head": {"sha": SHA}})

    async with services_for(handler) as services:
        prepared = await _run_prepare(services, runtime)

    written = _read_pairs(runtime.env_file)
    assert seen == ["/repos/Certora/example/pulls/4"]
    assert prepared.commit_sha == SHA
    assert written["CERTORA_PR_NUMBER"] == "4"
    assert written["CERTORA_CONFIGURATIONS_HASH"] == "f89e001a8e44f3833de185a028a62caa"
    assert prepared.cli_package == "certora-cli"
    assert processes == [
        ("uv", "tool", "install", "certora-cli"),
        ("uv", "tool", "list"),
    ]


async def test_prepare_other_event_uses_git_head(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    processes: list[tuple[str, ...]],
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    (tmp_path / "event.json").write_text("{}", encoding="utf-8")
    async with services_for(_no_calls) as services:
        prepared = await _run_prepare(services, runtime)
    written = _read_pairs(runtime.env_file)
    assert prepared.commit_sha == SHA
    assert written["CERTORA_PR_NUMBER"] == ""
    assert processes[0] == ("git", "rev-parse", "HEAD")


async def test_prepare_push_uses_github_sha(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    processes: list[tuple[str, ...]],
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("GITHUB_SHA", SHA)
    (tmp_path / "event.json").write_text("{}", encoding="utf-8")
    async with services_for(_no_calls) as services:
        prepared = await _run_prepare(services, runtime)
    assert prepared.commit_sha == SHA
    assert all(command[0] != "git" for command in processes)


async def test_prepare_needs_solc_versions_for_evm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.delenv("INPUT_SOLC_VERSIONS")
    async with services_for(_no_calls) as services:
        with pytest.raises(InputError, match="list of Solidity versions") as info:
            await _run_prepare(services, runtime)
    assert info.value.title == "Solidity Versions are missing"
    assert info.value.message.endswith("https://github.com/Certora/certora-run-action.")
    assert not runtime.env_file.exists()
    assert not (tmp_path / "certora-solc").exists()


async def test_prepare_accepts_an_empty_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    processes: list[tuple[str, ...]],
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("INPUT_CERTORA_KEY", "")
    monkeypatch.setenv("GITHUB_SHA", SHA)
    (tmp_path / "event.json").write_text("{}", encoding="utf-8")
    async with services_for(_no_calls) as services:
        await _run_prepare(services, runtime)
    assert processes


async def test_prepare_fails_on_an_unsupported_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("RUNNER_OS", "Windows")
    monkeypatch.setenv("RUNNER_ARCH", "X64")
    async with services_for(_no_calls) as services:
        with pytest.raises(InputError, match=r"Windows X64.*Linux X64, Linux ARM64"):
            await _run_prepare(services, runtime)
    assert not runtime.env_file.exists()
    assert not (tmp_path / "certora-solc").exists()


async def test_prepare_solc_versions_are_not_needed_for_solana(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    processes: list[tuple[str, ...]],
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("INPUT_ECOSYSTEM", "solana")
    monkeypatch.delenv("INPUT_SOLC_VERSIONS")
    monkeypatch.setenv("GITHUB_SHA", SHA)
    (tmp_path / "event.json").write_text("{}", encoding="utf-8")
    async with services_for(_no_calls) as services:
        await _run_prepare(services, runtime)
    assert processes


async def test_prepare_fails_on_an_empty_sha(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_run")
    (tmp_path / "event.json").write_text("{}", encoding="utf-8")
    async with services_for(_no_calls) as services:
        with pytest.raises(InputError, match="Could not determine the commit"):
            await _run_prepare(services, runtime)
    assert not runtime.env_file.exists()


async def test_prepare_install_failure_is_an_action_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runtime: Runtime,
    mocker: MockerFixture,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    monkeypatch.setenv("GITHUB_SHA", SHA)
    (tmp_path / "event.json").write_text("{}", encoding="utf-8")
    failing = FakeProcess(returncode=1)

    async def start(*_: str, **__: object) -> FakeProcess:
        return failing

    mocker.patch("asyncio.create_subprocess_exec", start)
    async with services_for(_no_calls) as services:
        with pytest.raises(ActionError, match="exit code 1"):
            await _run_prepare(services, runtime)
    assert not runtime.env_file.exists()
