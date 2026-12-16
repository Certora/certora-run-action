import json
from typing import TYPE_CHECKING

import httpx2
import pytest
import stamina
import structlog

from certora_run_action.errors import ActionError, ApiError
from certora_run_action.log import configure_logging
from certora_run_action.models.certora import VerifyRequest
from tests.conftest import SECRET

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    from certora_run_action.services import Services
    from tests.conftest import Handler

pytestmark = pytest.mark.anyio

AUDIENCE = "https://data-api.certora.com/ci/github"
OIDC_VALUE = "oidc-s3cr3t"
GROUP_ID = "6f0e4c1a-2f6b-4a53-9d0e-7a1b2c3d4e5f"
REQUEST = VerifyRequest(
    group_id=GROUP_ID,
    commit="a" * 40,
    pr_number=None,
    action_ref="main",
    replace_comments=True,
    config_hash=None,
    job_name=None,
    gh_review="always",
    gh_review_jobs="all",
    auto_rerun_timeouts=False,
    stable_status_name=False,
)


def _handler(seen: list[httpx2.Request], api: httpx2.Response) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.host == "token.example":
            return httpx2.Response(200, json={"value": OIDC_VALUE, "count": 1})
        return api

    return handler


async def test_token_request(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []
    async with services_for(_handler(seen, httpx2.Response(200))) as services:
        token = await services.certora.oidc.token(AUDIENCE)
        again = await services.certora.oidc.token(AUDIENCE)
    assert token.value.get_secret_value() == OIDC_VALUE
    assert again is token
    assert len(seen) == 1
    assert seen[0].method == "GET"
    assert seen[0].url.path == "/oidc"
    assert dict(seen[0].url.params) == {"api": "1", "audience": AUDIENCE}
    assert seen[0].headers["Authorization"] == f"bearer {SECRET}"


async def test_token_is_fetched_per_audience(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []
    async with services_for(_handler(seen, httpx2.Response(200))) as services:
        await services.certora.oidc.token(AUDIENCE)
        await services.certora.oidc.token("other")
    assert len(seen) == 2


async def test_token_error_has_a_title(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    answers = [503, 403]

    def handler(_: httpx2.Request) -> httpx2.Response:
        status = answers.pop(0)
        return httpx2.Response(status, json={"detail": "denied"})

    configure_logging(0)

    async with services_for(handler) as services:
        with stamina.set_testing(True, attempts=3), pytest.raises(ApiError) as info:
            await services.certora.oidc.token(AUDIENCE)
    assert info.value.title == "Token Retrieval Failed"
    assert info.value.message.endswith("Error 403: denied")
    assert SECRET not in info.value.message
    assert OIDC_VALUE not in info.value.message
    # Stamina logs the retry. The log must not show the request token.
    captured = capsys.readouterr()
    assert "retry_scheduled" in captured.out + captured.err
    assert SECRET not in captured.out + captured.err
    structlog.reset_defaults()


@pytest.mark.parametrize(
    "update",
    [
        {"actions_id_token_request_url": None},
        {"actions_id_token_request_token": None},
    ],
)
async def test_missing_runner_values(
    runner_env: object, update: dict[str, None]
) -> None:
    from certora_run_action.servers import resolve_server
    from certora_run_action.services import open_services
    from certora_run_action.settings import RunnerEnv

    assert isinstance(runner_env, RunnerEnv)
    env = runner_env.model_copy(update=update)
    async with open_services(env, resolve_server("production")) as services:
        with pytest.raises(ActionError) as info:
            await services.certora.oidc.token(AUDIENCE)
    assert info.value.title == "Token Retrieval Failed"
    assert "permissions: id-token: write" in info.value.message


async def test_verify_request(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []
    async with services_for(
        _handler(seen, httpx2.Response(200, json={"status": "OK"}))
    ) as services:
        response = await services.certora.verify(REQUEST)
    assert response.status == "OK"
    request = seen[-1]
    assert (request.method, request.url.path) == ("POST", "/v1/github-app/verify")
    assert request.headers["Authorization"] == f"Bearer {OIDC_VALUE}"
    body = json.loads(request.content)
    assert body["group_id"] == GROUP_ID
    assert body["pr_number"] is None
    assert body["config_hash"] is None
    assert body["job_name"] is None
    assert len(body) == 11


async def test_cancel_request(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []
    async with services_for(
        _handler(seen, httpx2.Response(200, json={"status": "OK"}))
    ) as services:
        response = await services.certora.cancel(GROUP_ID)
    assert response.status == "OK"
    request = seen[-1]
    assert (request.method, request.url.path) == ("POST", "/v1/github-app/cancel")
    assert request.url.params["groupId"] == GROUP_ID
    assert request.headers["Authorization"] == f"Bearer {OIDC_VALUE}"


async def test_verify_error_and_no_token_in_any_text(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    api = httpx2.Response(403, json={"detail": "No installation"})
    async with services_for(_handler([], api)) as services:
        with pytest.raises(ApiError) as info:
            await services.certora.verify(REQUEST)
        configure_logging(0)
        structlog.get_logger().info("loaded", services=services)
        texts = [repr(services), repr(services.certora.oidc)]
    structlog.reset_defaults()
    error = info.value
    assert error.title == "Certora GitHub Application Integration Missing"
    assert error.message == (
        "No Certora key or Certora GitHub App installation found for this repository. "
        "Install the Certora GitHub App from https://app.certora.com, or set the "
        "certora-key input. Without a key, the action needs certora-cli "
        "8.22.0 or newer. Error 403: No installation"
    )
    captured = capsys.readouterr()
    texts += [error.message, error.title, repr(error), captured.out, captured.err]
    texts += [repr(await _token_of(services_for))]
    assert all(OIDC_VALUE not in text and SECRET not in text for text in texts)


async def _token_of(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> object:
    async with services_for(_handler([], httpx2.Response(200))) as services:
        return await services.certora.oidc.token(AUDIENCE)


async def test_cancel_error_has_the_cancel_text(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    api = httpx2.Response(404, json={"detail": "No group"})
    async with services_for(_handler([], api)) as services:
        with pytest.raises(ApiError) as info:
            await services.certora.cancel(GROUP_ID)
    assert info.value.title == "Certora GitHub Application Integration Missing"
    assert info.value.message.startswith("There was an issue executing the API call")
    assert info.value.message.endswith("Error 404: No group")
