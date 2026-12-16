from typing import TYPE_CHECKING

import httpx2
import pytest

from tests.conftest import SECRET, Handler

pytestmark = pytest.mark.anyio

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    from certora_run_action.services import Services
    from certora_run_action.settings import RunnerEnv


async def test_clients_have_their_base_urls(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    async with services_for(lambda _: httpx2.Response(200)) as services:
        assert str(services.github.client.base_url) == "https://api.github.com"
        assert str(services.certora.client.base_url) == "https://data-api.certora.com"
        assert str(services.solc.client.base_url) == "https://binaries.soliditylang.org"
        assert services.github.client.headers["Authorization"] == f"Bearer {SECRET}"


async def test_clients_close_after_the_block(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    async with services_for(lambda _: httpx2.Response(200)) as services:
        client = services.github.client
        assert not client.is_closed
    assert client.is_closed


async def test_clients_close_after_an_exception(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    clients: list[httpx2.AsyncClient] = []

    async def fail_inside_block() -> None:
        async with services_for(lambda _: httpx2.Response(200)) as services:
            clients.append(services.certora.client)
            msg = "boom"
            raise RuntimeError(msg)

    with pytest.raises(RuntimeError):
        await fail_inside_block()
    assert clients[0].is_closed


async def test_no_token_means_no_authorization_header(runner_env: RunnerEnv) -> None:
    from certora_run_action.servers import resolve_server
    from certora_run_action.services import open_services

    env = runner_env.model_copy(
        update={"github_token": None, "actions_id_token_request_url": None}
    )
    async with open_services(env, resolve_server("staging")) as services:
        assert "Authorization" not in services.github.client.headers
        assert services.certora.oidc.client is None
        assert (
            str(services.certora.client.base_url) == "https://data-api-stg.certora.com"
        )
