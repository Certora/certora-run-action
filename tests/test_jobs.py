import asyncio
import os
import sys
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from certora_run_action.jobs import (
    ProverJob,
    WorkspaceCopy,
    run_phase,
)

pytestmark = [pytest.mark.anyio, pytest.mark.timeout(30)]

# Starts, then waits for the file `release` in the directory `argv[1]`.
_WAIT = """
import os, sys, time, pathlib
d = pathlib.Path(sys.argv[1])
(d / ("started-" + str(os.getpid()))).touch()
while not (d / "release").exists():
    time.sleep(0.01)
"""

_SLEEP = """
import os, sys, time, pathlib
pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(30)
"""

_NLINK = "import os; print(os.getcwd(), os.stat('data.txt').st_nlink)"


def _job(
    tmp_path: Path,
    name: str,
    code: str,
    *words: str,
    **kwargs: object,
) -> ProverJob:
    return ProverJob(
        line=name,
        program=(sys.executable, "-c", code),
        words=words,
        options=(),
        log_file=tmp_path / "logs" / f"{name}.log",
        workdir=kwargs.pop("workdir", tmp_path),  # type: ignore[arg-type]
        **kwargs,  # type: ignore[arg-type]
    )


async def _started(directory: Path, count: int) -> None:
    while len(list(directory.glob("started-*"))) < count:  # noqa: ASYNC110 The test polls a file, and no event exists to wait on.
        await asyncio.sleep(0.01)


@pytest.mark.parametrize(("limit", "expected"), [(2, 2), (0, 4)])
async def test_limit_of_running_processes(
    tmp_path: Path, limit: int, expected: int
) -> None:
    jobs = [_job(tmp_path, f"j{i}", _WAIT, str(tmp_path)) for i in range(4)]
    task = asyncio.create_task(run_phase(jobs, "compile", limit))
    # Without a limit, all 4 processes start before any of them ends.
    await _started(tmp_path, expected)
    await asyncio.sleep(0.1)
    assert len(list(tmp_path.glob("started-*"))) == expected
    (tmp_path / "release").touch()
    assert await task == [0, 0, 0, 0]


async def test_cancelled_job_kills_its_process(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    task = asyncio.create_task(
        run_phase([_job(tmp_path, "j", _SLEEP, str(pid_file))], "compile", 1)
    )
    while not pid_file.exists() or not pid_file.read_text():  # noqa: ASYNC110 The test polls a file, and no event exists to wait on.
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)


def test_repr_hides_the_environment(tmp_path: Path) -> None:
    job = _job(tmp_path, "j", "pass", env={"CERTORAKEY": "secret-value"})
    assert "secret-value" not in repr(job)


async def test_failed_job_does_not_cancel_the_others(tmp_path: Path) -> None:
    jobs = [
        _job(tmp_path, "bad", "import sys; sys.exit(3)"),
        _job(tmp_path, "good", "print('ok')"),
    ]
    assert await run_phase(jobs, "compile", 0) == [3, 0]
    assert jobs[1].log_file.read_text() == "ok\n"


async def test_output_and_errors_go_to_the_log(tmp_path: Path) -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr)"
    job = _job(tmp_path, "j", code)
    assert await run_phase([job], "compile", 1) == [0]
    assert sorted(job.log_file.read_text().split()) == ["err", "out"]


async def test_program_that_cannot_start_fails_the_job(tmp_path: Path) -> None:
    job = ProverJob(
        line="x",
        program=(str(tmp_path / "missing"),),
        words=(),
        options=(),
        log_file=tmp_path / "x.log",
        workdir=tmp_path,
    )
    with capture_logs() as logs:
        assert await run_phase([job], "compile", 1) == [1]
    assert "Could not run the job" in job.log_file.read_text()
    assert logs[0]["log_level"] == "error"


@pytest.mark.parametrize(("hard_links", "links"), [(True, 2), (False, 1)])
async def test_copy_is_made_once_and_deleted_after_the_last_phase(
    tmp_path: Path,
    hard_links: bool,  # noqa: FBT001 A bool parameter of a parametrized test.
    links: int,
) -> None:
    source = tmp_path / "ws"
    (source / "sub").mkdir(parents=True)
    (source / "sub" / "data.txt").write_text("x")
    target = tmp_path / "runs" / "abc"
    job = _job(
        tmp_path,
        "j",
        _NLINK,
        workdir=target / "sub",
        copy=WorkspaceCopy(source, target, hard_links),
    )
    assert await run_phase([job], "compile", 1) == [0]
    assert target.is_dir()
    # A second copy would fail on the existing links.
    assert await run_phase([job], "submit", 1, last=True) == [0]
    assert not target.exists()
    assert (source / "sub" / "data.txt").read_text() == "x"
    cwd, nlink = job.log_file.read_text().splitlines()[0].split()
    assert Path(cwd).resolve() == (target / "sub").resolve()
    assert int(nlink) == links


async def test_failed_copy_fails_the_job(tmp_path: Path) -> None:
    job = _job(
        tmp_path,
        "j",
        "print(1)",
        copy=WorkspaceCopy(tmp_path / "missing", tmp_path / "runs", hard_links=False),
    )
    assert await run_phase([job], "compile", 1) == [1]
    assert "Could not run the job" in job.log_file.read_text()


def test_command_adds_the_compile_flag_only_in_the_compile_phase(
    tmp_path: Path,
) -> None:
    job = ProverJob(
        line="l",
        program=("p",),
        words=("w",),
        options=("o",),
        log_file=tmp_path / "a.log",
        workdir=tmp_path,
    )
    assert job.command("compile") == ["p", "w", "--compilation_steps_only", "o"]
    assert job.command("submit") == ["p", "w", "o"]
