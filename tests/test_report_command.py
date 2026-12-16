import json
from typing import TYPE_CHECKING

import httpx2
import pytest

from certora_run_action.commands.prepare import Prepared
from certora_run_action.commands.report import CUT_NOTE, MAX_BODY_LENGTH, report
from certora_run_action.errors import ApiError
from certora_run_action.report import Report
from certora_run_action.settings import Inputs
from tests.conftest import SECRET

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    from certora_run_action.services import Services
    from certora_run_action.settings import RunnerEnv
    from tests.conftest import Handler

pytestmark = pytest.mark.anyio

MARKER_HASH = "<!-- add-pr-comment:hash -->"
MARKER_GROUP = "<!-- add-pr-comment:gid -->"


class Env:
    """The values of `prepare`, the report file and the requests of one test."""

    def __init__(self, tmp_path: Path, pr_number: int | None) -> None:  # noqa: D107 A test helper class.
        self.report_file = tmp_path / "REPORT.md"
        self.report_file.write_text("report\n")
        self.prepared = Prepared(
            commit_sha="a" * 40,
            pr_number=pr_number,
            group_id="gid",
            log_dir=tmp_path,
            report_file=self.report_file,
            message_suffix="s",
            config_hash="hash",
            cli_package="certora-cli",
            lines=["x"],
            certora_env={},
        )
        self.requests: list[httpx2.Request] = []

    def sent(self) -> list[tuple[str, str]]:
        """Return the method and the path of each request."""
        return [(r.method, r.url.path) for r in self.requests]


@pytest.fixture
def make_env(tmp_path: Path) -> Callable[..., Env]:
    def make(pr_number: int | None = 3) -> Env:
        return Env(tmp_path, pr_number)

    return make


def inputs(**values: object) -> Inputs:
    return Inputs.model_validate(
        {"configurations": "x", "certora_key": SECRET, **values}
    )


def result(total: int = 1, failed: int = 1) -> Report:
    return Report("report\n", total, failed)


def recording(env: Env, comments: list[dict[str, object]] | None = None) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        env.requests.append(request)
        path = request.url.path
        if path.endswith("/pulls"):
            return httpx2.Response(200, json=[{"number": 9, "head": {"sha": "a"}}])
        if request.method == "GET":
            return httpx2.Response(200, json=comments or [])
        return httpx2.Response(200, json={"id": 1, "body": ""})

    return handler


async def test_new_comment_has_the_marker_and_the_report(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    async with services_for(recording(env)) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    assert env.sent() == [
        ("GET", "/repos/Certora/example/issues/3/comments"),
        ("POST", "/repos/Certora/example/issues/3/comments"),
    ]
    body = json.loads(env.requests[1].content)["body"]
    assert body.startswith(f"{MARKER_HASH}\n\nreport\n")


async def test_marker_comment_of_a_user_is_not_updated(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    planted = [{"id": 77, "body": MARKER_HASH, "user": {"type": "User"}}]
    async with services_for(recording(env, planted)) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    assert env.sent()[-1] == ("POST", "/repos/Certora/example/issues/3/comments")


async def test_marker_uses_the_group_id_without_replace_comments(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    async with services_for(recording(env)) as services:
        await report(
            inputs(replace_comments=False),
            runner_env,
            env.prepared,
            services,
            result(),
            failed=True,
        )
    assert json.loads(env.requests[1].content)["body"].startswith(MARKER_GROUP)


async def test_existing_comment_on_page_2_is_updated(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()

    def handler(request: httpx2.Request) -> httpx2.Response:
        env.requests.append(request)
        if request.method == "GET":
            if request.url.params["page"] == "1":
                return httpx2.Response(
                    200, json=[{"id": i, "body": "x"} for i in range(100)]
                )
            return httpx2.Response(
                200,
                json=[{"id": 77, "body": MARKER_HASH, "user": {"type": "Bot"}}],
            )
        return httpx2.Response(200, json={"id": 77, "body": ""})

    async with services_for(handler) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    assert env.sent()[-1] == ("PATCH", "/repos/Certora/example/issues/comments/77")
    assert ("POST", "/repos/Certora/example/issues/3/comments") not in env.sent()


async def test_run_page_link_is_appended_to_the_report(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    async with services_for(recording(env)) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    link = "[Download Logs](https://github.com/Certora/example/actions/runs/42)"
    assert env.report_file.read_text() == f"report\n{link}\n"
    assert link in json.loads(env.requests[1].content)["body"]


@pytest.mark.parametrize(
    ("has_result", "failed", "comment_fail_only"),
    [
        (True, False, True),
        (False, True, True),
        (False, False, False),
    ],
)
async def test_no_comment_when_a_stop_condition_holds(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    *,
    has_result: bool,
    failed: bool,
    comment_fail_only: bool,
) -> None:
    env = make_env()
    async with services_for(recording(env)) as services:
        await report(
            inputs(comment_fail_only=comment_fail_only),
            runner_env,
            env.prepared,
            services,
            result() if has_result else None,
            failed=failed,
        )
    assert env.requests == []


async def test_no_comment_when_no_job_started(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    async with services_for(recording(env)) as services:
        await report(
            inputs(),
            runner_env,
            env.prepared,
            services,
            result(total=0, failed=0),
            failed=True,
        )
    assert env.requests == []


async def test_comment_when_comment_fail_only_is_false(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    async with services_for(recording(env)) as services:
        await report(
            inputs(comment_fail_only=False),
            runner_env,
            env.prepared,
            services,
            result(failed=0),
            failed=False,
        )
    assert env.sent()[-1][0] == "POST"


async def test_pr_number_comes_from_the_commit(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env(pr_number=None)
    async with services_for(recording(env)) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    assert env.sent() == [
        ("GET", f"/repos/Certora/example/commits/{'a' * 40}/pulls"),
        ("GET", "/repos/Certora/example/issues/9/comments"),
        ("POST", "/repos/Certora/example/issues/9/comments"),
    ]


async def test_no_pull_request_stops_without_a_comment(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env(pr_number=None)

    def handler(request: httpx2.Request) -> httpx2.Response:
        env.requests.append(request)
        return httpx2.Response(200, json=[])

    async with services_for(handler) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    assert len(env.requests) == 1


async def test_long_body_is_cut_at_a_line_break(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    env.report_file.write_text("".join(f"line {i:05d}\n" for i in range(10_000)))
    async with services_for(recording(env)) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    body = json.loads(env.requests[1].content)["body"]
    assert len(body) <= MAX_BODY_LENGTH
    assert body.endswith(f"\n{CUT_NOTE}")
    last_line = body.splitlines()[-2]
    assert last_line.startswith("line ")
    assert len(last_line) == len("line 00000")


def forbidden(env: Env, *, header: bool, failing: str) -> Handler:
    """Answer 403 to the calls that end with `failing`, and 200 to the others."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        env.requests.append(request)
        if f"{request.method} {request.url.path}".endswith(failing):
            headers = {"X-Accepted-GitHub-Permissions": "pull_requests=write"}
            return httpx2.Response(
                403, json={"detail": "Forbidden"}, headers=headers if header else None
            )
        return recording(env)(request)

    return handler


async def test_missing_permission_to_comment_warns_and_passes(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = make_env()
    handler = forbidden(
        env, header=True, failing="POST /repos/Certora/example/issues/3/comments"
    )
    async with services_for(handler) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    lines = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::")]
    expected = (
        "::warning title=No PR comment::The token has no permission to comment on the "
        "pull request. It needs pull-requests: write. The full report is in the logs "
        "artifact on the run page: https://github.com/Certora/example/actions/runs/42"
    )
    assert lines == [expected]


async def test_missing_permission_for_the_commit_lookup_warns_and_passes(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = make_env(pr_number=None)
    handler = forbidden(env, header=True, failing=f"/commits/{'a' * 40}/pulls")
    async with services_for(handler) as services:
        await report(
            inputs(), runner_env, env.prepared, services, result(), failed=True
        )
    assert len(env.requests) == 1
    assert "::warning title=No PR comment::" in capsys.readouterr().out


async def test_forbidden_without_the_permission_header_fails(
    make_env: Callable[..., Env],
    runner_env: RunnerEnv,
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    env = make_env()
    handler = forbidden(
        env, header=False, failing="POST /repos/Certora/example/issues/3/comments"
    )
    async with services_for(handler) as services:
        with pytest.raises(ApiError, match="Error 403: Forbidden"):
            await report(
                inputs(), runner_env, env.prepared, services, result(), failed=True
            )
