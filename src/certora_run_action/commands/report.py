from typing import TYPE_CHECKING

import structlog

from certora_run_action.errors import MissingPermissionError
from certora_run_action.gha import Runtime, append_text

if TYPE_CHECKING:
    from certora_run_action.commands.prepare import Prepared
    from certora_run_action.report import Report
    from certora_run_action.services import Services
    from certora_run_action.settings import Inputs, RunnerEnv

log = structlog.get_logger(__name__)

# The limit of a comment body that `mshick/add-pr-comment` used.
MAX_BODY_LENGTH = 61_440
CUT_NOTE = "The report was cut because it is too long. The full report is in the logs."


def _cut(body: str) -> str:
    if len(body) <= MAX_BODY_LENGTH:
        return body
    # The first line is the marker, so a line break always exists.
    end = body.rfind("\n", 0, MAX_BODY_LENGTH - len(CUT_NOTE) - 1)
    return f"{body[:end]}\n{CUT_NOTE}"


async def report(
    inputs: Inputs,
    env: RunnerEnv,
    prepared: Prepared,
    services: Services,
    result: Report | None,
    *,
    failed: bool,
) -> None:
    """Add the run page link, then create or update the PR comment.

    Args:
        inputs: The action inputs.
        env: The runner environment.
        prepared: The values from `prepare`.
        services: The API classes.
        result: The report of the jobs, or None if no job started.
        failed: Whether the run failed.

    The function stops without an error if the comment is not needed, if the commit has
    no pull request, or if the token has no permission to comment. The last case writes
    a warning annotation.
    """
    if result is None or not (result.total_jobs or result.failed_jobs):
        log.info("no job started, so no comment")
        return
    append_text(prepared.report_file, f"[Download Logs]({env.run_url})\n")
    if inputs.comment_fail_only and not failed:
        log.info("the run did not fail and comment-fail-only is true, so no comment")
        return
    try:
        await _comment(inputs, prepared, services)
    except MissingPermissionError as exc:
        # GitHub writes `pull_requests=write`. The workflow key is `pull-requests: write`.
        permission = exc.permission.replace("_", "-").replace("=", ": ")
        Runtime.warning(
            "The token has no permission to comment on the pull request. "
            f"It needs {permission}. "
            f"The full report is in the logs artifact on the run page: {env.run_url}",
            "No PR comment",
        )


async def _comment(inputs: Inputs, prepared: Prepared, services: Services) -> None:
    number = prepared.pr_number
    if number is None:
        pulls = await services.github.list_pulls_for_commit(prepared.commit_sha)
        if not pulls:
            log.info("the commit has no pull request, so no comment")
            return
        number = pulls[0].number
    marker_id = prepared.config_hash if inputs.replace_comments else prepared.group_id
    marker = f"<!-- add-pr-comment:{marker_id} -->"
    text = prepared.report_file.read_text(encoding="utf-8")
    body = _cut(f"{marker}\n\n{text}")
    existing = await services.github.find_comment(number, marker)
    if existing is None:
        await services.github.create_comment(number, body)
    else:
        await services.github.update_comment(existing.id, body)
