import json
from typing import TYPE_CHECKING

import httpx2
import pytest

from certora_run_action.errors import ApiError
from tests.conftest import SECRET

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from contextlib import AbstractAsyncContextManager

    from certora_run_action.github_api import GitHubApi
    from certora_run_action.services import Services
    from tests.conftest import Handler

pytestmark = pytest.mark.anyio


async def test_get_pull(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200, json={"number": 5, "head": {"sha": "abc"}, "state": "open"}
        )

    async with services_for(handler) as services:
        pull = await services.github.get_pull(5)
    assert (pull.number, pull.head.sha) == (5, "abc")
    assert seen[0].url.path == "/repos/Certora/example/pulls/5"


async def test_client_sends_the_api_version_header(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=[])

    async with services_for(handler) as services:
        await services.github.list_pulls_for_commit("abc")
    assert seen[0].headers["X-GitHub-Api-Version"] == "2022-11-28"


async def test_list_pulls_for_commit(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200,
            json=[
                {"number": 7, "head": {"sha": "a"}},
                {"number": 9, "head": {"sha": "b"}},
            ],
        )

    async with services_for(handler) as services:
        pulls = await services.github.list_pulls_for_commit("abc")
    assert [pull.number for pull in pulls] == [7, 9]
    assert seen[0].url.path == "/repos/Certora/example/commits/abc/pulls"


async def test_find_comment_reads_all_pages(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    pages: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/repos/Certora/example/issues/3/comments"
        assert request.url.params["per_page"] == "100"
        page = request.url.params["page"]
        pages.append(page)
        if page == "1":
            return httpx2.Response(
                200, json=[{"id": i, "body": "other"} for i in range(100)]
            )
        return httpx2.Response(
            200,
            json=[
                {"id": 500, "body": "<!-- m -->\ntext", "user": {"type": "Bot"}},
                {"id": 501, "body": "<!-- m -->", "user": {"type": "Bot"}},
            ],
        )

    async with services_for(handler) as services:
        comment = await services.github.find_comment(3, "<!-- m -->")
    assert comment is not None
    assert comment.id == 500
    assert pages == ["1", "2"]


async def test_find_comment_returns_none_without_a_match(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=[{"id": 1, "body": "other"}])

    async with services_for(handler) as services:
        assert await services.github.find_comment(3, "<!-- m -->") is None


@pytest.mark.parametrize(
    ("comments", "expected"),
    [
        ([{"id": 1, "body": "<!-- m -->", "user": {"type": "User"}}], None),
        ([{"id": 1, "body": "<!-- m -->"}], None),
        (
            [
                {"id": 1, "body": "<!-- m -->", "user": {"type": "User"}},
                {"id": 2, "body": "<!-- m -->", "user": {"type": "Bot"}},
            ],
            2,
        ),
    ],
)
async def test_find_comment_skips_a_marker_that_no_bot_wrote(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    comments: list[dict[str, object]],
    expected: int | None,
) -> None:
    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=comments)

    async with services_for(handler) as services:
        comment = await services.github.find_comment(3, "<!-- m -->")
    assert (comment.id if comment else None) == expected


async def test_create_and_update_comment(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"id": 8, "body": "x"})

    async with services_for(handler) as services:
        await services.github.create_comment(3, "x")
        await services.github.update_comment(8, "y")
    assert (seen[0].method, seen[0].url.path) == (
        "POST",
        "/repos/Certora/example/issues/3/comments",
    )
    assert json.loads(seen[0].content) == {"body": "x"}
    assert (seen[1].method, seen[1].url.path) == (
        "PATCH",
        "/repos/Certora/example/issues/comments/8",
    )
    assert json.loads(seen[1].content) == {"body": "y"}


PULLS_HINT = "Check the GITHUB_TOKEN and the job's pull-requests permission."
CALLS: dict[str, tuple[Callable[[GitHubApi], Awaitable[object]], str, str]] = {
    "get_pull": (
        lambda api: api.get_pull(5),
        "PR lookup failed",
        f"Could not fetch pull request #5 in Certora/example. {PULLS_HINT}",
    ),
    "list_pulls": (
        lambda api: api.list_pulls_for_commit("abc"),
        "PR lookup failed",
        f"Could not list the pull requests of commit abc in Certora/example. {PULLS_HINT}",
    ),
    "find_comment": (
        lambda api: api.find_comment(3, "m"),
        "PR comment lookup failed",
        f"Could not read the comments of pull request #3 in Certora/example. {PULLS_HINT}",
    ),
    "create_comment": (
        lambda api: api.create_comment(3, "x"),
        "PR comment failed",
        f"Could not create a comment on pull request #3 in Certora/example. {PULLS_HINT}",
    ),
    "update_comment": (
        lambda api: api.update_comment(8, "x"),
        "PR comment failed",
        f"Could not update comment 8 in Certora/example. {PULLS_HINT}",
    ),
}


@pytest.mark.parametrize("name", list(CALLS))
async def test_http_error_names_the_missing_permission(
    name: str,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    call, title, message = CALLS[name]

    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(403, json={"detail": "Forbidden"})

    async with services_for(handler) as services:
        with pytest.raises(ApiError) as info:
            await call(services.github)
        client_text = repr(services.github) + str(services.github)
    error = info.value
    assert (error.title, error.message) == (title, f"{message} Error 403: Forbidden")
    captured = capsys.readouterr()
    texts = [repr(error), str(error), client_text, captured.out]
    assert all(SECRET not in text for text in [*texts, captured.err])
