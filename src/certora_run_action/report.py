import re
from dataclasses import dataclass

from certora_run_action.configs import common_prefix

_LINK_LINE = re.compile(
    r"^Follow your job and see verification results at (https://\S+)", re.MULTILINE
)
_LEGACY_LINK = re.compile(
    r"https://(?:vaas-dev|vaas-stg|prover)\.certora\.com/[^/\n]+/[0-9]+/[a-zA-Z0-9-]+/?.*\?.*anonymousKey=[a-zA-Z0-9-]+"
)


@dataclass(frozen=True, slots=True)
class JobOutcome:
    """The result of one configuration, for the report.

    Attributes:
        line: The configuration line.
        exit_code: The exit code of the last process of the job.
        log_name: The log file name, relative to the log directory.
        link: The job link, or None.
    """

    line: str
    exit_code: int
    log_name: str
    link: str | None = None


@dataclass(frozen=True, slots=True)
class Report:
    """The Markdown report and the job counts.

    Attributes:
        markdown: The report text.
        total_jobs: The number of jobs that started and have a link, or compiled.
        failed_jobs: The number of jobs with an exit code other than 0.
    """

    markdown: str
    total_jobs: int
    failed_jobs: int


def parse_link(log_text: str) -> str | None:
    """Find the job link in a log, as `scripts/run-certora.sh:205-210` does.

    Args:
        log_text: The text of the log file of a job.

    Returns:
        The link of the last line that starts with `Follow your job and see verification
        results at`. If there is none, the first link of the legacy pattern. Otherwise None.
    """
    links = _LINK_LINE.findall(log_text)
    if links:
        return str(links[-1])
    legacy = _LEGACY_LINK.search(log_text)
    return str(legacy.group(0)) if legacy else None


def build_report(
    job_name: str,
    group_id: str,
    outcomes: list[JobOutcome],
    *,
    compile_only: bool,
    waited: bool = False,
) -> Report:
    """Build the report as `scripts/run-certora.sh:158-226` does.

    Args:
        job_name: The `job-name` input.
        group_id: The group ID.
        outcomes: The results, one for each configuration.
        compile_only: Whether the last phase was the compile phase.
        waited: Whether the jobs waited for the results. A job with exit code 0 then has
            the status `Passed`, also without a link.

    Returns:
        The report. A failed job and a submitted job without a link do not count in
        `total_jobs`. A passed job counts.
    """
    prefix = common_prefix([outcome.line for outcome in outcomes])
    rows = []
    total = len(outcomes)
    failed = 0
    for outcome in outcomes:
        config = outcome.line.removeprefix(prefix)
        if outcome.exit_code != 0:
            total -= 1
            failed += 1
            status, link = f"Failed ({outcome.exit_code})", "-"
        elif compile_only:
            status, link = "Compiled", "-"
        elif waited:
            status = "Passed"
            link = "-" if outcome.link is None else f"[link]({outcome.link})"
        elif outcome.link is None:
            total -= 1
            status, link = "Submitted", "-"
        else:
            status, link = "Submitted", f"[link]({outcome.link})"
        rows.append(f"| {config} | {status} | {link} | {outcome.log_name} |\n")
    markdown = (
        f"## Certora Run Started ({job_name})\n\n"
        f"- Group ID: {group_id}\n\n"
        "| Config | Status | Link | Log File |\n"
        "|--------|--------|------|----------|\n"
        + "".join(rows)
        + "\n### Certora Run Summary\n\n"
        f"- Started {total} jobs\n"
        f"- {failed} jobs failed\n\n"
    )
    return Report(markdown, total, failed)
