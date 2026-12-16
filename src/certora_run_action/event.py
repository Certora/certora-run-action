from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from certora_run_action.errors import InputError

if TYPE_CHECKING:
    from certora_run_action.models.github import EventPayload

_SHA_TITLE = "Commit SHA not resolved"

type ShaSource = Literal["event", "github_api", "git"]


@dataclass(frozen=True, slots=True)
class EventRef:
    """The commit and the pull request that an event points to.

    Attributes:
        commit_sha: The SHA from the event, or None if `source` is not `event`.
        pr_number: The pull request number, or None.
        source: Where the SHA comes from. `github_api` means the head of the pull request
            `pr_number`. `git` means `git rev-parse HEAD`.
    """

    commit_sha: str | None
    pr_number: int | None
    source: ShaSource


def _resolve_issue_comment(payload: EventPayload) -> EventRef:
    # issue_comment fires for issues and for pull requests. The key `issue.pull_request`
    # exists only for a pull request, and then `issue.number` is the pull request number.
    issue = payload.issue
    if issue is None or issue.pull_request is None or not issue.pull_request.url:
        msg = (
            "issue_comment was raised on an issue, not a pull request, "
            "so there is no commit to verify."
        )
        raise InputError(msg, title="Not a pull request")
    return EventRef(None, issue.number, "github_api")


def _sha_message(event_name: str) -> str:
    return f"Could not determine the commit to report against for event '{event_name}'."


def resolve_event(
    event_name: str, payload: EventPayload, github_sha: str | None
) -> EventRef:
    """Find the commit and the pull request for an event, as `action.yml:232-284` does.

    Args:
        event_name: The `GITHUB_EVENT_NAME` value.
        payload: The event payload.
        github_sha: The `GITHUB_SHA` value, for a `push` event.

    Returns:
        The reference. Use `require_commit_sha` on the result for the final SHA.
    """
    pull = payload.pull_request
    pull_number = pull.number if pull else None
    commit_sha: str | None
    pr_number: int | None = None
    source: ShaSource = "event"
    if event_name == "pull_request":
        commit_sha = pull.head.sha if pull else None
        pr_number = pull_number
    elif event_name == "push":
        commit_sha = github_sha
    elif event_name == "workflow_run":
        run = payload.workflow_run
        commit_sha = run.head_commit.id if run and run.head_commit else None
    elif event_name == "commit_comment":
        commit_sha = payload.comment.commit_id if payload.comment else None
    elif event_name == "issue_comment":
        return _resolve_issue_comment(payload)
    elif event_name == "pull_request_review":
        commit_sha = payload.review.commit_id if payload.review else None
        pr_number = pull_number
    elif event_name == "pull_request_review_comment":
        commit_sha = payload.comment.commit_id if payload.comment else None
        pr_number = pull_number
    else:
        commit_sha = None
        source = "git"
    return EventRef(commit_sha, pr_number, source)


def require_commit_sha(commit_sha: str | None, event_name: str) -> str:
    """Make sure that the commit SHA has a value.

    Args:
        commit_sha: The SHA that the event, the API or git gave.
        event_name: The `GITHUB_EVENT_NAME` value, for the error text.

    Returns:
        The SHA.

    Raises:
        InputError: If the SHA is None or empty.
    """
    if not commit_sha:
        raise InputError(_sha_message(event_name), title=_SHA_TITLE)
    return commit_sha
