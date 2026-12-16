import asyncio
import contextlib
import os
import shutil
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Literal

import structlog

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

log = structlog.get_logger(__name__)

Phase = Literal["compile", "submit"]


@dataclass(frozen=True, slots=True)
class WorkspaceCopy:
    """The copy of the workspace that a job uses.

    Attributes:
        source: The workspace directory.
        target: The directory of the copy.
        hard_links: Whether to link the files instead of copying them.
    """

    source: Path
    target: Path
    hard_links: bool


@dataclass(slots=True)
class ProverJob:
    """One prover CLI job for one configuration line.

    Attributes:
        line: The configuration line.
        program: The program and its fixed arguments, for example `uvx --from <package> <entry>`.
        words: The words of the configuration line.
        options: The arguments after the compile flag: `--debug`, `--msg`, `--server`,
            `--group_id` and `--wait_for_results`.
        log_file: The file for the standard output and the standard error of the job.
        workdir: The directory where the process runs.
        copy: The workspace copy that the job creates before its first process, or None.
        env: The environment of the process. None means the environment of this process.
    """

    line: str
    program: tuple[str, ...]
    words: tuple[str, ...]
    options: tuple[str, ...]
    log_file: Path
    workdir: Path
    copy: WorkspaceCopy | None = None
    env: Mapping[str, str] | None = field(default=None, repr=False)

    def command(self, phase: Phase) -> list[str]:
        """Build the command line of a phase.

        Args:
            phase: The phase.

        Returns:
            The program, the words, the compile flag for the compile phase, then the options.
        """
        flag = ["--compilation_steps_only"] if phase == "compile" else []
        return [*self.program, *self.words, *flag, *self.options]

    async def remove_copy(self) -> None:
        """Delete the workspace copy, if the job has one. The log file stays."""
        if self.copy is not None:
            await asyncio.to_thread(
                partial(shutil.rmtree, self.copy.target, ignore_errors=True)
            )


def _copy_workspace(copy: WorkspaceCopy) -> None:
    shutil.copytree(
        copy.source,
        copy.target,
        symlinks=True,
        copy_function=os.link if copy.hard_links else shutil.copy2,
        dirs_exist_ok=True,
    )


async def _wait_or_kill(process: asyncio.subprocess.Process) -> int:
    try:
        return await process.wait()
    except asyncio.CancelledError:
        # Do not leave the prover process behind when the job is cancelled.
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise


async def _execute(job: ProverJob, phase: Phase) -> int:
    logger = log.bind(config=job.line, phase=phase)
    handle = None
    try:
        job.log_file.parent.mkdir(parents=True, exist_ok=True)
        handle = job.log_file.open("ab")
        # The compile phase is the first phase of a job, so it makes the copy.
        if job.copy is not None and phase == "compile":
            await asyncio.to_thread(_copy_workspace, job.copy)
        process = await asyncio.create_subprocess_exec(
            *job.command(phase),
            stdout=handle,
            stderr=asyncio.subprocess.STDOUT,
            cwd=job.workdir,
            env=job.env,
        )
        return await _wait_or_kill(process)
    except OSError as exc:
        # A failed log file, copy or start fails this job only.
        message = f"Could not run the job: {exc}"
        logger.error(message)  # noqa: TRY400 The cause is in the message.
        if handle is not None:
            handle.write(f"{message}\n".encode())
        return 1
    finally:
        if handle is not None:
            handle.close()


async def _run_job(
    job: ProverJob, phase: Phase, semaphore: asyncio.Semaphore, *, last: bool
) -> int:
    try:
        async with semaphore:
            return await _execute(job, phase)
    finally:
        if last:
            await job.remove_copy()


async def run_phase(
    jobs: list[ProverJob], phase: Phase, limit: int, *, last: bool = False
) -> list[int]:
    """Run one phase for all jobs.

    A failed process does not cancel the other jobs.

    Args:
        jobs: The jobs.
        phase: The phase.
        limit: The number of processes that can run at the same time. 0 means no limit.
        last: Whether this is the last phase of the jobs. Each job deletes its workspace copy
            when its process ends.

    Returns:
        The exit code of each job, in the order of the jobs.
    """
    # With no limit, the semaphore has room for every job.
    semaphore = asyncio.Semaphore(limit or len(jobs))
    async with asyncio.TaskGroup() as group:
        tasks = [
            group.create_task(_run_job(job, phase, semaphore, last=last))
            for job in jobs
        ]
    return [task.result() for task in tasks]
