import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

from certora_run_action.configs import (
    configurations_hash,
    job_name_hash,
    normalize_configurations,
)
from certora_run_action.errors import InputError
from certora_run_action.event import require_commit_sha, resolve_event
from certora_run_action.gha import Runtime
from certora_run_action.models.github import EventPayload
from certora_run_action.packages import cli_package, vyper_package
from certora_run_action.processes import run_process
from certora_run_action.servers import resolve_server
from certora_run_action.solc import platform

if TYPE_CHECKING:
    from pathlib import Path

    from certora_run_action.services import Services
    from certora_run_action.settings import Inputs, RunnerEnv

log = structlog.get_logger(__name__)

_DOC_LINK = "For more details please refer to the documentation at https://github.com/Certora/certora-run-action."


def _check_required(inputs: Inputs) -> None:
    if inputs.ecosystem == "evm" and not inputs.solc_versions:
        msg = (
            "Please provide a valid list of Solidity versions when using 'evm' "
            f"ecosystem. {_DOC_LINK}"
        )
        raise InputError(msg, title="Solidity Versions are missing")


@dataclass(frozen=True, slots=True)
class Prepared:
    """The values that `prepare` computes for the phases and the report.

    Attributes:
        commit_sha: The commit that the jobs verify.
        pr_number: The pull request number, or None if the event has none.
        group_id: The job group ID.
        log_dir: The directory of the job logs.
        report_file: The file of the Markdown report.
        message_suffix: The end of the `--msg` option of the jobs.
        config_hash: The hash for the PR comment marker and the status name.
        cli_package: The `certora-cli` package that `uvx` runs.
        lines: The normalized configuration lines.
        certora_env: The `CERTORA_*` variables for the jobs and the later steps.
    """

    commit_sha: str
    pr_number: int | None
    group_id: str
    log_dir: Path
    report_file: Path
    message_suffix: str
    config_hash: str
    cli_package: str
    lines: list[str]
    certora_env: dict[str, str]


def _create_files(
    solc_dir: Path, log_dir: Path, configurations_file: Path, lines: list[str]
) -> None:
    solc_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    configurations_file.write_text(
        "".join(f"{line}\n" for line in lines), encoding="utf-8"
    )


async def _install_tools(inputs: Inputs) -> str:
    package = cli_package(inputs.cli_release, inputs.cli_version)
    if package.warning:
        Runtime.warning(package.warning[1], package.warning[0])
    log.info("installing certora-cli", package=package.name)
    await run_process("uv", "tool", "install", package.name)
    await run_process("uv", "tool", "list")
    if inputs.vyper_version:
        vyper = vyper_package(inputs.vyper_version)
        log.info("installing vyper", package=vyper)
        await run_process("uv", "tool", "install", vyper)
        await run_process("uv", "tool", "list")
        await run_process("vyper", "--version")
    return package.name


async def prepare(
    inputs: Inputs,
    env: RunnerEnv,
    runtime: Runtime,
    services: Services,
) -> Prepared:
    """Run the `prepare` phase.

    Args:
        inputs: The action inputs.
        env: The runner environment.
        runtime: The runner files and annotations.
        services: The API classes.

    Returns:
        The values for the next phases.

    Raises:
        InputError: If a required value is missing, or the runner has no solc binaries.
    """
    _check_required(inputs)
    if inputs.solc_versions:
        # Fail before any download.
        platform(env.runner_os, env.runner_arch)
    solc_dir = env.solc_dir
    logs_dir = env.logs_dir
    payload = EventPayload.model_validate_json(
        env.github_event_path.read_text(encoding="utf-8")
    )
    ref = resolve_event(env.github_event_name, payload, env.github_sha)
    sha: str | None
    if ref.source == "github_api":
        assert ref.pr_number is not None
        sha = (await services.github.get_pull(ref.pr_number)).head.sha
    elif ref.source == "git":
        sha = await run_process("git", "rev-parse", "HEAD", capture=True)
    else:
        sha = ref.commit_sha
    commit_sha = require_commit_sha(sha, env.github_event_name)
    short_sha = commit_sha[:12]

    group_id = str(uuid.uuid4())
    # Write it first, so the log artifact has a name also when a later line fails.
    runtime.set_output("group_id", group_id)
    log_dir = logs_dir / group_id
    report_file = logs_dir / f"REPORT-{group_id}.md"

    server = resolve_server(inputs.server)

    lines = normalize_configurations(inputs.configurations)
    configurations_file = logs_dir / f"REPORT-{group_id}-configurations"
    _create_files(solc_dir, log_dir, configurations_file, lines)
    config_hash = (
        job_name_hash(inputs.job_name)
        if inputs.job_name_as_message_id
        else configurations_hash(lines)
    )

    package_name = await _install_tools(inputs)

    certora_env = {
        "CERTORA_PR_NUMBER": "" if ref.pr_number is None else str(ref.pr_number),
        "CERTORA_LOG_DIR": str(log_dir),
        "CERTORA_REPORT_FILE": str(report_file),
        "CERTORA_ACTION_REF": env.github_action_ref,
        "CERTORA_SUBDOMAIN": server.subdomain,
        "CERTORA_API_SUBDOMAIN": server.api_subdomain,
        "CERTORA_CONFIGURATIONS_FILE": str(configurations_file),
        "CERTORA_CONFIGURATIONS_HASH": config_hash,
    }
    for name, value in certora_env.items():
        runtime.export(name, value)
    return Prepared(
        commit_sha=commit_sha,
        pr_number=ref.pr_number,
        group_id=group_id,
        log_dir=log_dir,
        report_file=report_file,
        message_suffix=f"GH:{env.github_repository}/{short_sha}",
        config_hash=config_hash,
        cli_package=package_name,
        lines=lines,
        certora_env=certora_env,
    )
