import asyncio
import os
import secrets
from pathlib import Path
from typing import TYPE_CHECKING

import structlog

from certora_run_action.commands.prepare import Prepared, prepare
from certora_run_action.commands.report import report as comment_on_pr
from certora_run_action.configs import (
    common_prefix,
    job_message,
    run_dir_hash,
    split_words,
)
from certora_run_action.errors import ActionError, InputError
from certora_run_action.gha import group
from certora_run_action.jobs import ProverJob, WorkspaceCopy, run_phase
from certora_run_action.models.certora import VerifyRequest
from certora_run_action.processes import run_process
from certora_run_action.report import JobOutcome, Report, build_report, parse_link
from certora_run_action.solc import install, platform

if TYPE_CHECKING:
    from certora_run_action.gha import Runtime
    from certora_run_action.services import Services
    from certora_run_action.settings import Inputs, RunnerEnv

log = structlog.get_logger(__name__)

# The levels of `debug-level` above this one add `--debug`.
_DEBUG_FLAG_LEVEL = 1

_ENTRY_POINTS = {
    "evm": "certoraRun",
    "solana": "certoraSolanaProver",
    "sui": "certoraSuiProver",
    "soroban": "certoraSorobanProver",
}


def _job_environ(inputs: Inputs) -> dict[str, str]:
    """Return the environment of the action without the secrets of the runner.

    The jobs run user code (build commands, `build.rs`), so they do not get the action
    inputs (`INPUT_CERTORA_KEY`, `INPUT_GITHUB_TOKEN`), the `ACTIONS_*` tokens of the
    runner or `GITHUB_TOKEN`. The OIDC login without a key needs the two
    `ACTIONS_ID_TOKEN_REQUEST_*` values. All other variables pass, because user builds
    can need variables of the workflow.
    """
    oidc = (
        {"ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"}
        if inputs.certora_key is None
        else set()
    )
    return {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("INPUT_")
        and (not name.startswith("ACTIONS_") or name in oidc)
        and name != "GITHUB_TOKEN"
    }


def _build_jobs(
    inputs: Inputs,
    env: RunnerEnv,
    prepared: Prepared,
    launcher: tuple[str, ...],
) -> list[ProverJob]:
    lines = prepared.lines
    prefix = common_prefix(lines)
    workdir = Path.cwd().resolve()
    workspace = env.github_workspace.resolve()
    if inputs.use_workspace_dir:
        relative = None
    else:
        try:
            relative = workdir.relative_to(workspace)
        except ValueError:
            msg = f"The working directory {workdir} is not below the workspace {workspace}."
            raise InputError(msg, title="Invalid working directory") from None
    # The jobs get the `CERTORA_*` values and the solc directory in memory. The runner
    # applies `$GITHUB_ENV` to the later steps only.
    child_env = {**_job_environ(inputs), **prepared.certora_env}
    child_env["PATH"] = f"{env.solc_dir}{os.pathsep}{os.environ.get('PATH', '')}"
    # The CLI sends this value to Certora with each job, so Certora can count the runs of
    # each mode.
    child_env["CERTORA_CI_CLIENT"] = (
        "certora-run-action/sync"
        if inputs.wait_for_results
        else "certora-run-action/async"
    )
    if inputs.certora_key is None:
        child_env.setdefault("CERTORA_GITHUB_OIDC", "1")
    else:
        child_env["CERTORAKEY"] = inputs.certora_key.get_secret_value()
    jobs = []
    for line in lines:
        words = split_words(line)
        options = [
            *(["--debug"] if inputs.debug_level > _DEBUG_FLAG_LEVEL else []),
            "--msg",
            job_message(line, prefix, prepared.message_suffix),
            "--server",
            inputs.server,
            "--group_id",
            prepared.group_id,
            "--wait_for_results",
            "all" if inputs.wait_for_results else "none",
        ]
        copy = None
        job_dir = workdir
        if relative is not None:
            target = env.runner_temp.resolve() / "certora-runs" / run_dir_hash(line)
            copy = WorkspaceCopy(workspace, target, inputs.use_hard_links)
            job_dir = target / relative
        # The name has no `/`, so the file is directly in the log folder, also for a path
        # such as `../x.conf`. The name does not start with `.`, because the log upload
        # skips hidden files.
        name = words[0].replace("/", "_").lstrip(".")
        log_file = prepared.log_dir / f"{name}-{secrets.token_hex(6)}.log"
        jobs.append(
            ProverJob(
                line=line,
                program=launcher,
                words=tuple(words),
                options=tuple(options),
                log_file=log_file,
                workdir=job_dir,
                copy=copy,
                env=child_env,
            )
        )
    return jobs


async def check_github_app(
    services: Services, inputs: Inputs, env: RunnerEnv, prepared: Prepared
) -> None:
    """Make the GitHub App check between the compile and the submit phase.

    Args:
        services: The API classes.
        inputs: The action inputs.
        env: The runner environment.
        prepared: The values from `prepare`.

    Raises:
        ApiError: If the Certora API rejects the check.
    """
    log.info("checking the GitHub App integration")
    request = VerifyRequest(
        group_id=prepared.group_id,
        commit=prepared.commit_sha,
        pr_number=prepared.pr_number,
        action_ref=env.github_action_ref,
        replace_comments=inputs.replace_comments,
        config_hash=prepared.config_hash or None,
        job_name=inputs.job_name or None,
        gh_review=inputs.gh_review,
        gh_review_jobs=inputs.gh_review_jobs,
        auto_rerun_timeouts=inputs.auto_rerun_timeouts,
        stable_status_name=inputs.stable_status_name,
    )
    await services.certora.verify(request)


def _write_report(
    inputs: Inputs,
    prepared: Prepared,
    jobs: list[ProverJob],
    codes: list[int],
    *,
    compile_only: bool,
) -> Report:
    log_dir = prepared.log_dir
    outcomes = [
        JobOutcome(
            job.line,
            code,
            str(job.log_file.relative_to(log_dir)),
            None
            if compile_only or code != 0
            else parse_link(job.log_file.read_text(encoding="utf-8", errors="replace")),
        )
        for job, code in zip(jobs, codes, strict=True)
    ]
    report = build_report(
        inputs.job_name,
        prepared.group_id,
        outcomes,
        compile_only=compile_only,
        waited=inputs.wait_for_results,
    )
    prepared.report_file.write_text(report.markdown, encoding="utf-8")
    for path in log_dir.rglob("*"):
        if path.is_file() and path.stat().st_size == 0:
            path.unlink()
    return report


async def _run_jobs(
    inputs: Inputs,
    env: RunnerEnv,
    runtime: Runtime,
    services: Services,
    prepared: Prepared,
) -> Report:
    launcher = (
        "uvx",
        "--from",
        prepared.cli_package,
        _ENTRY_POINTS[inputs.ecosystem],
    )
    log.info("configurations", lines=prepared.lines)
    if inputs.use_workspace_dir and not inputs.run_serially:
        runtime.warning(
            "use-workspace-dir is true but run-serially is false: configurations run "
            "concurrently in a shared working directory and may race on shared build "
            "artifacts. Consider setting run-serially to true.",
            "Possible race conditions",
        )
    jobs = _build_jobs(inputs, env, prepared, launcher)
    steps_only = inputs.compilation_steps_only
    try:
        with group("compile"):
            await run_process(*launcher, "--version")
            codes = await run_phase(
                jobs, "compile", inputs.compile_limit, last=steps_only
            )
        compile_only = steps_only or any(codes)
        if not compile_only:
            with group("submit"):
                # The synchronous mode skips this check. Without a key, the jobs still
                # log in with GitHub OIDC.
                if not inputs.wait_for_results:
                    await check_github_app(services, inputs, env, prepared)
                codes = await run_phase(jobs, "submit", inputs.submit_limit, last=True)
    finally:
        # Also after an error or a cancel. A failed compile phase is the last phase.
        await asyncio.gather(*(job.remove_copy() for job in jobs))
    return _write_report(inputs, prepared, jobs, codes, compile_only=compile_only)


async def run(
    inputs: Inputs,
    env: RunnerEnv,
    runtime: Runtime,
    services: Services,
) -> None:
    """Run the action: prepare, the compile and submit phases, then the report.

    The report also runs after an error in a phase or after a failed job. The function
    then raises the error after the report. If `prepare` fails, no job started, so
    there is no report.

    Args:
        inputs: The action inputs.
        env: The runner environment.
        runtime: The runner files and annotations.
        services: The API classes.

    Raises:
        ActionError: After the report, if a job failed.
    """
    if inputs.wait_for_results:
        message = (
            "The input wait-for-results is true, so the action waits for the prover "
            "results. We do not recommend this synchronous mode. Use the asynchronous "
            "mode with the Certora Run Application."
        )
        if inputs.certora_key is None:
            message += (
                " The input certora-key is empty, so the jobs log in with GitHub OIDC. "
                "The login with GitHub OIDC needs the Certora Run Application on the "
                "repository and permissions: id-token: write. To run without them, set "
                "certora-key."
            )
        runtime.warning(message, "Synchronous mode")
    with group("prepare"):
        prepared = await prepare(inputs, env, runtime, services)
        if inputs.solc_versions:
            await install(
                services.solc,
                platform(env.runner_os, env.runner_arch),
                inputs.solc_versions,
                inputs.solc_remove_version_prefix,
                env.solc_dir,
            )
    result = None
    failure: Exception | None = None
    try:
        result = await _run_jobs(inputs, env, runtime, services, prepared)
    except Exception as exc:  # noqa: BLE001 The report runs first. The code raises the error after it.
        failure = exc
    else:
        if result.failed_jobs:
            msg = "Some configurations failed! Please check the logs."
            failure = ActionError(msg, title="Jobs failed")
    with group("report"):
        try:
            await comment_on_pr(
                inputs, env, prepared, services, result, failed=failure is not None
            )
        except Exception:
            if failure is None:
                raise
            log.exception("the report failed")
    if failure is not None:
        raise failure
