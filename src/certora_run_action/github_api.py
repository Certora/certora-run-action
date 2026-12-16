from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import TypeAdapter

from certora_run_action.http import send
from certora_run_action.models.github import IssueComment, PullRequest

if TYPE_CHECKING:
    import httpx2

_PULLS = TypeAdapter(list[PullRequest])
_COMMENTS = TypeAdapter(list[IssueComment])
_PAGE_SIZE = 100


@dataclass(frozen=True, slots=True)
class GitHubApi:
    """The GitHub API.

    Every method sends its request up to 3 times. It raises `ApiError` if GitHub answers
    with an error status after the last attempt. It raises `MissingPermissionError` for a 403
    that names the missing permission.

    Attributes:
        client: Client for the GitHub API.
        repository: The repository of the run, as `owner/name`.
    """

    client: httpx2.AsyncClient
    repository: str

    async def _send(
        self,
        method: str,
        path: str,
        *,
        title: str,
        action: str,
        permission: str,
        **kwargs: Any,  # noqa: ANN401 The keyword arguments of `httpx2.AsyncClient.request`.
    ) -> httpx2.Response:
        message = (
            f"Could not {action} in {self.repository}. "
            f"Check the GITHUB_TOKEN and the job's {permission} permission."
        )
        return await send(
            self.client,
            method,
            f"/repos/{self.repository}{path}",
            attempts=3,
            title=title,
            message=message,
            **kwargs,
        )

    async def get_pull(self, number: int) -> PullRequest:
        """Get a pull request.

        Args:
            number: The pull request number.

        Returns:
            The pull request.
        """
        response = await self._send(
            "GET",
            f"/pulls/{number}",
            title="PR lookup failed",
            action=f"fetch pull request #{number}",
            permission="pull-requests",
        )
        return PullRequest.model_validate_json(response.content)

    async def list_pulls_for_commit(self, sha: str) -> list[PullRequest]:
        """List the pull requests that contain a commit.

        Args:
            sha: The commit SHA.

        Returns:
            The pull requests, in the order of GitHub.
        """
        response = await self._send(
            "GET",
            f"/commits/{sha}/pulls",
            title="PR lookup failed",
            action=f"list the pull requests of commit {sha}",
            permission="pull-requests",
        )
        return _PULLS.validate_json(response.content)

    async def find_comment(self, number: int, marker: str) -> IssueComment | None:
        """Find the first comment of a pull request that a bot wrote and that has a marker.

        Any user can write the marker in a comment. The action updates only a comment
        that a bot wrote, for example `github-actions[bot]` or a GitHub App.

        Args:
            number: The pull request number.
            marker: The text to search for in the comment bodies.

        Returns:
            The comment, or None if no comment of a bot has the marker.
        """
        page = 1
        while True:
            response = await self._send(
                "GET",
                f"/issues/{number}/comments",
                title="PR comment lookup failed",
                action=f"read the comments of pull request #{number}",
                permission="pull-requests",
                params={"per_page": _PAGE_SIZE, "page": page},
            )
            comments = _COMMENTS.validate_json(response.content)
            for comment in comments:
                if (
                    comment.body
                    and marker in comment.body
                    and comment.user is not None
                    and comment.user.type == "Bot"
                ):
                    return comment
            if len(comments) < _PAGE_SIZE:
                return None
            page += 1

    async def create_comment(self, number: int, body: str) -> IssueComment:
        """Create a comment on a pull request.

        Args:
            number: The pull request number.
            body: The comment text.

        Returns:
            The created comment.
        """
        response = await self._send(
            "POST",
            f"/issues/{number}/comments",
            title="PR comment failed",
            action=f"create a comment on pull request #{number}",
            permission="pull-requests",
            json={"body": body},
        )
        return IssueComment.model_validate_json(response.content)

    async def update_comment(self, comment_id: int, body: str) -> IssueComment:
        """Replace the text of a comment.

        Args:
            comment_id: The comment ID.
            body: The new comment text.

        Returns:
            The updated comment.
        """
        response = await self._send(
            "PATCH",
            f"/issues/comments/{comment_id}",
            title="PR comment failed",
            action=f"update comment {comment_id}",
            permission="pull-requests",
            json={"body": body},
        )
        return IssueComment.model_validate_json(response.content)
