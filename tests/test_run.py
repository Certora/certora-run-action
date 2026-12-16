import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from certora_run_action.commands.prepare import Prepared
from certora_run_action.commands.run import run
from certora_run_action.configs import run_dir_hash
from certora_run_action.errors import ActionError, InputError
from certora_run_action.settings import Inputs, RunnerEnv
from tests.conftest import SECRET

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytest_mock import MockerFixture

    from certora_run_action.gha import Runtime

pytestmark = [pytest.mark.anyio, pytest.mark.timeout(30)]

FAKE_CLI = """
import json, os, sys
from pathlib import Path

# The first three arguments are `--from <package> <entry point>` of `uvx`.
args = sys.argv[4:]
if args == ["--version"]:
    print("fake 1.0")
    sys.exit(0)
call = {
    "cwd": os.getcwd(),
    "args": args,
    "key": os.environ.get("CERTORAKEY"),
    "certora": {k: v for k, v in os.environ.items() if k.startswith("CERTORA")},
    "path": os.environ["PATH"],
    "names": sorted(os.environ),
    "leaked": [
        n
        for n in ("COMMIT_SHA", "SHORT_COMMIT_SHA", "GROUP_ID", "MESSAGE_SUFFIX", "CERT_CLI_PACKAGE")
        if n in os.environ
    ],
}
with Path(os.environ["FAKE_CALLS"]).open("a") as file:
    file.write(json.dumps(call) + "\\n")
if "fail" in args[0]:
    print("compile error")
    sys.exit(1)
if "--compilation_steps_only" not in args:
    print(f"Follow your job and see verification results at https://x.example/{args[0]}")
"""


class Setup:
    """The files and the objects of one run. The constructor sets the environment."""

    def __init__(  # noqa: D107 A test helper class.
        self,
        tmp_path: Path,
        runner_env: RunnerEnv,
        runtime: Runtime,
        monkeypatch: pytest.MonkeyPatch,
        lines: list[str],
    ) -> None:
        self.runner_env = runner_env
        self.runtime = runtime
        self.workspace = runner_env.github_workspace
        self.workspace.mkdir()
        (self.workspace / "sub").mkdir()
        (self.workspace / "contract.sol").write_text("x")
        self.temp = runner_env.runner_temp
        self.solc_dir = runner_env.solc_dir
        self.log_dir = tmp_path / "logs"
        self.log_dir.mkdir()
        self.report_file = tmp_path / "REPORT.md"
        self.calls_file = tmp_path / "calls"
        self.lines = lines
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        uvx = bin_dir / "uvx"
        uvx.write_text(f"#!{sys.executable}\n{FAKE_CLI}")
        uvx.chmod(0o755)
        self.prepared = Prepared(
            commit_sha="a" * 40,
            pr_number=None,
            group_id="gid",
            log_dir=self.log_dir,
            report_file=self.report_file,
            message_suffix="GH:o/r/aaa",
            config_hash="h",
            cli_package="certora-cli",
            lines=lines,
            certora_env={"CERTORA_LOG_DIR": str(self.log_dir), "CERTORA_PR_NUMBER": ""},
        )
        monkeypatch.setenv("FAKE_CALLS", str(self.calls_file))
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        for name in [n for n in os.environ if n.startswith("CERTORA")]:
            monkeypatch.delenv(name)
        monkeypatch.chdir(self.workspace)

    def patch(self, mocker: MockerFixture) -> None:
        """Replace the services, `prepare` and the report. A test can call it first."""
        if hasattr(self, "services"):
            return
        self.services = mocker.MagicMock()
        self.services.certora.verify = mocker.AsyncMock()
        self.prepare = mocker.patch(
            "certora_run_action.commands.run.prepare",
            mocker.AsyncMock(return_value=self.prepared),
        )
        self.comment = mocker.patch(
            "certora_run_action.commands.run.comment_on_pr", mocker.AsyncMock()
        )

    async def run(self, mocker: MockerFixture, **inputs: Any) -> None:  # noqa: ANN401 The test helper passes the inputs on.
        """Run the command with the fake CLI."""
        values = {
            "configurations": "\n".join(self.lines),
            "certora_key": SECRET,
            "job_name": "job",
        }
        self.patch(mocker)
        await run(
            Inputs(**{**values, **inputs}),
            self.runner_env,
            self.runtime,
            self.services,
        )

    def calls(self) -> list[dict[str, Any]]:
        """Read the calls that the fake CLI recorded."""
        if not self.calls_file.exists():
            return []
        return [json.loads(line) for line in self.calls_file.read_text().splitlines()]

    def report_call(self) -> Any:  # noqa: ANN401 The type is a mock call.
        """Return the arguments of the report call."""
        call = self.comment.await_args
        assert call is not None
        return call

    def counts(self) -> tuple[int, int]:
        """Read the job counts that the report step got."""
        result = self.report_call().args[4]
        return result.total_jobs, result.failed_jobs

    def logs(self) -> list[Path]:
        """List the log files."""
        return sorted(path for path in self.log_dir.rglob("*") if path.is_file())

    def copies(self) -> list[Path]:
        """List the workspace copies."""
        return list(self.temp.glob("certora-runs/*"))


@pytest.fixture
def make_setup(
    tmp_path: Path,
    runner_env: RunnerEnv,
    runtime: Runtime,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., Setup]:
    def make(*lines: str) -> Setup:
        return Setup(tmp_path, runner_env, runtime, monkeypatch, list(lines))

    return make


async def test_compile_then_submit(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    setup = make_setup("conf/a.conf --rule r", "conf/b.conf")
    await setup.run(mocker)
    calls = setup.calls()
    assert len(calls) == 4
    compile_calls = [c for c in calls if "--compilation_steps_only" in c["args"]]
    assert len(compile_calls) == 2
    submit = next(
        c for c in calls if c["args"][0] == "conf/a.conf" and c not in compile_calls
    )
    assert submit["args"][:3] == ["conf/a.conf", "--rule", "r"]
    assert submit["args"][3:] == [
        "--msg",
        "a.conf --rule r GH:o/r/aaa",
        "--server",
        "production",
        "--group_id",
        "gid",
        "--wait_for_results",
        "none",
    ]
    assert submit["key"] == SECRET
    assert setup.counts() == (2, 0)
    report = setup.report_file.read_text()
    assert (
        "| a.conf --rule r | Submitted | [link](https://x.example/conf/a.conf) |"
        in report
    )
    assert "- Started 2 jobs" in report
    assert setup.copies() == []
    assert len(setup.logs()) == 2
    assert setup.report_call().kwargs == {"failed": False}
    # The key reaches the child environment only.
    captured = capsys.readouterr()
    texts = [report, captured.out, captured.err]
    texts += [path.read_text() for path in setup.logs()]
    assert all(SECRET not in text for text in texts)


async def test_solc_is_installed_before_the_first_phase(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    install = mocker.patch(
        "certora_run_action.commands.run.install", new_callable=mocker.AsyncMock
    )

    def check_no_phase_ran(*_: object) -> None:
        assert setup.calls() == []

    install.side_effect = check_no_phase_ran
    await setup.run(mocker, solc_versions="0.8.0", solc_remove_version_prefix="0.")
    install.assert_awaited_once_with(
        setup.services.solc, "linux-amd64", "0.8.0", "0.", setup.solc_dir
    )
    assert len(setup.calls()) == 2


async def test_solc_is_not_installed_without_versions(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    install = mocker.patch(
        "certora_run_action.commands.run.install", new_callable=mocker.AsyncMock
    )
    await setup.run(mocker)
    install.assert_not_awaited()


async def test_github_app_is_checked_once_between_the_phases(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, job_name="")
    setup.services.certora.verify.assert_awaited_once()
    request = setup.services.certora.verify.await_args.args[0]
    assert request.group_id == "gid"
    assert request.commit == "a" * 40
    assert request.pr_number is None
    assert request.job_name is None
    assert request.config_hash == "h"


async def test_failed_compile_stops_before_submit(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("fail.conf", "ok.conf")
    with pytest.raises(ActionError, match="configurations failed"):
        await setup.run(mocker)
    assert all("--compilation_steps_only" in c["args"] for c in setup.calls())
    assert setup.counts() == (1, 1)
    report = setup.report_file.read_text()
    assert "| fail.conf | Failed (1) | - |" in report
    assert "| ok.conf | Compiled | - |" in report
    assert setup.copies() == []
    # The log of the job that compiled has no output, so it is deleted.
    assert len(setup.logs()) == 1
    setup.services.certora.verify.assert_not_awaited()
    # The report still runs, and it knows that the run failed.
    setup.comment.assert_awaited_once()
    assert setup.report_call().kwargs == {"failed": True}


async def test_compilation_steps_only_runs_one_phase(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, compilation_steps_only=True)
    assert len(setup.calls()) == 1
    assert setup.counts() == (1, 0)
    assert "| a.conf | Compiled | - |" in setup.report_file.read_text()
    setup.services.certora.verify.assert_not_awaited()
    assert setup.copies() == []
    # The compile phase prints nothing, so the empty log file is deleted.
    assert setup.logs() == []


async def test_job_runs_in_the_same_sub_directory_of_the_copy(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = make_setup("a.conf")
    monkeypatch.chdir(setup.workspace / "sub")
    await setup.run(mocker, compilation_steps_only=True)
    expected = setup.temp.resolve() / "certora-runs" / run_dir_hash("a.conf") / "sub"
    assert Path(setup.calls()[0]["cwd"]).resolve() == expected


async def test_workspace_dir_is_used_without_a_copy(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, use_workspace_dir=True, run_serially=True)
    assert {Path(c["cwd"]).resolve() for c in setup.calls()} == {
        setup.workspace.resolve()
    }
    assert not (setup.temp / "certora-runs").exists()
    assert setup.workspace.is_dir()


async def test_workspace_dir_without_run_serially_warns(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, use_workspace_dir=True, compilation_steps_only=True)
    assert "::warning title=Possible race conditions::" in capsys.readouterr().out


async def test_working_directory_outside_the_workspace_is_an_error(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    setup = make_setup("a.conf")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(InputError):
        await setup.run(mocker)


async def test_copies_are_deleted_after_an_error_between_the_phases(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    mocker.patch(
        "certora_run_action.commands.run.check_github_app",
        side_effect=RuntimeError("boom"),
    )
    with pytest.raises(RuntimeError):
        await setup.run(mocker)
    assert setup.copies() == []


async def test_jobs_get_only_certora_names_and_the_solc_directory(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, compilation_steps_only=True)
    (call,) = setup.calls()
    assert call["certora"] == {
        **setup.prepared.certora_env,
        "CERTORAKEY": SECRET,
        "CERTORA_CI_CLIENT": "certora-run-action/async",
    }
    assert call["leaked"] == []
    assert call["path"].startswith(f"{setup.solc_dir}{os.pathsep}")


RUNNER_SECRETS = {
    "INPUT_GITHUB_TOKEN": "t1",
    "INPUT_OTHER": "x",
    "ACTIONS_ORCHESTRATION_ID": "o",
    "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.example",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "t2",
    "GITHUB_TOKEN": "t3",
    "MY_RPC_URL": "https://rpc.example",
}


@pytest.mark.parametrize(
    ("key", "passed"),
    [
        (SECRET, {"MY_RPC_URL"}),
        (
            None,
            {
                "MY_RPC_URL",
                "ACTIONS_ID_TOKEN_REQUEST_URL",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
            },
        ),
    ],
)
async def test_jobs_do_not_get_the_secrets_of_the_runner(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    key: str | None,
    passed: set[str],
) -> None:
    setup = make_setup("a.conf")
    for name, value in RUNNER_SECRETS.items():
        monkeypatch.setenv(name, value)
    await setup.run(mocker, certora_key=key, compilation_steps_only=True)
    (call,) = setup.calls()
    assert set(call["names"]) & RUNNER_SECRETS.keys() == passed
    assert not [n for n in call["names"] if n.startswith("INPUT_")]
    assert call["key"] == key
    assert call["certora"].get("CERTORA_GITHUB_OIDC") == (None if key else "1")


async def test_a_config_path_with_dots_writes_the_log_in_the_log_folder(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("../x.conf")
    await setup.run(mocker)
    (log,) = setup.logs()
    assert log.parent == setup.log_dir
    assert log.name.startswith("_x.conf-")
    report = setup.report_file.read_text()
    assert (
        f"| x.conf | Submitted | [link](https://x.example/../x.conf) | {log.name} |"
        in report
    )


async def test_an_empty_key_turns_on_oidc_for_the_jobs(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, certora_key=None, compilation_steps_only=True)
    (call,) = setup.calls()
    assert call["key"] is None
    assert call["certora"]["CERTORA_GITHUB_OIDC"] == "1"


async def test_a_key_does_not_turn_on_oidc(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, compilation_steps_only=True)
    (call,) = setup.calls()
    assert call["key"] == SECRET
    assert "CERTORA_GITHUB_OIDC" not in call["certora"]


async def test_a_value_of_the_user_for_oidc_is_kept(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = make_setup("a.conf")
    monkeypatch.setenv("CERTORA_GITHUB_OIDC", "0")
    await setup.run(mocker, certora_key=None, compilation_steps_only=True)
    (call,) = setup.calls()
    assert call["certora"]["CERTORA_GITHUB_OIDC"] == "0"


async def test_phases_are_folded_in_the_log(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker)
    lines = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::")]
    names = ["prepare", "compile", "submit", "report"]
    assert lines == [m for n in names for m in (f"::group::{n}", "::endgroup::")]


async def test_report_runs_and_the_error_stays_after_an_error_in_a_phase(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    mocker.patch(
        "certora_run_action.commands.run.check_github_app",
        side_effect=RuntimeError("boom"),
    )
    with pytest.raises(RuntimeError, match="boom"):
        await setup.run(mocker)
    setup.comment.assert_awaited_once()
    assert setup.report_call().args[4] is None
    assert setup.report_call().kwargs == {"failed": True}


async def test_no_report_runs_if_prepare_fails(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    setup.patch(mocker)
    setup.prepare.side_effect = InputError("bad", title="t")
    with pytest.raises(InputError):
        await setup.run(mocker)
    setup.comment.assert_not_awaited()
    assert setup.calls() == []


async def test_a_failed_report_does_not_hide_the_job_error(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("fail.conf")
    setup.patch(mocker)
    setup.comment.side_effect = RuntimeError("report")
    with pytest.raises(ActionError, match="configurations failed"):
        await setup.run(mocker)


async def test_a_failed_report_is_an_error_if_the_jobs_passed(
    make_setup: Callable[..., Setup], mocker: MockerFixture
) -> None:
    setup = make_setup("a.conf")
    setup.patch(mocker)
    setup.comment.side_effect = RuntimeError("report")
    with pytest.raises(RuntimeError, match="report"):
        await setup.run(mocker)


async def test_wait_for_results_skips_the_github_app_check_and_waits(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, wait_for_results=True)
    setup.services.certora.verify.assert_not_awaited()
    submit = next(
        c for c in setup.calls() if "--compilation_steps_only" not in c["args"]
    )
    assert submit["args"][-2:] == ["--wait_for_results", "all"]
    assert submit["certora"]["CERTORA_CI_CLIENT"] == "certora-run-action/sync"
    assert "| a.conf | Passed | [link](https://x.example/a.conf) |" in (
        setup.report_file.read_text()
    )
    warnings = [
        x for x in capsys.readouterr().out.splitlines() if x.startswith("::warning")
    ]
    assert len(warnings) == 1
    assert "::warning title=Synchronous mode::" in warnings[0]
    assert "We do not recommend this synchronous mode" in warnings[0]
    assert "asynchronous mode with the Certora Run Application" in warnings[0]
    assert "GitHub OIDC" not in warnings[0]


async def test_wait_for_results_without_a_key_warns_about_oidc(
    make_setup: Callable[..., Setup],
    mocker: MockerFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    setup = make_setup("a.conf")
    await setup.run(mocker, wait_for_results=True, certora_key=None)
    setup.services.certora.verify.assert_not_awaited()
    warnings = [
        x for x in capsys.readouterr().out.splitlines() if x.startswith("::warning")
    ]
    assert len(warnings) == 1
    oidc = "The input certora-key is empty, so the jobs log in with GitHub OIDC"
    assert oidc in warnings[0]
    assert "permissions: id-token: write" in warnings[0]
