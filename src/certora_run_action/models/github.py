from certora_run_action.models import Model


class PullHead(Model):
    """The head of a pull request from the GitHub API."""

    sha: str


class PullRequest(Model):
    """A pull request from the GitHub API."""

    number: int
    head: PullHead


class CommentUser(Model):
    """The author of a comment from the GitHub API."""

    type: str


class IssueComment(Model):
    """A comment on a pull request from the GitHub API."""

    id: int
    body: str | None = None
    user: CommentUser | None = None


class EventCommit(Model):
    """The `head_commit` object of a `workflow_run` event."""

    id: str | None = None


class EventWorkflowRun(Model):
    """The `workflow_run` object of an event."""

    head_commit: EventCommit | None = None


class EventCommitId(Model):
    """The `comment` and `review` objects of an event."""

    commit_id: str | None = None


class EventIssuePullRequest(Model):
    """The `issue.pull_request` object. GitHub sets it only on a pull request."""

    url: str | None = None


class EventIssue(Model):
    """The `issue` object of an event."""

    number: int
    pull_request: EventIssuePullRequest | None = None


class EventPayload(Model):
    """The fields of the event payload that `prepare` reads. All are optional."""

    pull_request: PullRequest | None = None
    workflow_run: EventWorkflowRun | None = None
    comment: EventCommitId | None = None
    issue: EventIssue | None = None
    review: EventCommitId | None = None
