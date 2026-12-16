from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx2

from certora_run_action.certora_api import CertoraApi, OidcTokenSource
from certora_run_action.github_api import GitHubApi
from certora_run_action.http import build_client
from certora_run_action.solc import SolcSource

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from certora_run_action.servers import Server
    from certora_run_action.settings import RunnerEnv

SOLC_LIST_URL = "https://binaries.soliditylang.org"
SOLC_READ_TIMEOUT = 90


@dataclass(frozen=True, slots=True)
class Services:
    github: GitHubApi
    certora: CertoraApi
    solc: SolcSource


@asynccontextmanager
async def open_services(
    env: RunnerEnv, server: Server, transport: httpx2.AsyncBaseTransport | None = None
) -> AsyncIterator[Services]:
    """Open the clients and the API classes for one command run.

    Args:
        env: The runner environment.
        server: The Certora server of the run.
        transport: A transport for all clients. Only tests set it.

    Yields:
        The services. The block closes every client when it ends, also after an exception.
    """
    github_headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if env.github_token is not None:
        github_headers["Authorization"] = (
            f"Bearer {env.github_token.get_secret_value()}"
        )
    certora_url = f"https://{server.api_subdomain}.certora.com"
    async with AsyncExitStack() as stack:
        github = await stack.enter_async_context(
            build_client(
                env.github_api_url, headers=github_headers, transport=transport
            )
        )
        certora = await stack.enter_async_context(
            build_client(certora_url, transport=transport)
        )
        oidc = None
        if env.actions_id_token_request_url:
            # A base URL with a query breaks in httpx2, so the client gets the host only.
            host = httpx2.URL(env.actions_id_token_request_url).copy_with(
                path="/", query=None
            )
            oidc = await stack.enter_async_context(
                build_client(str(host), transport=transport)
            )
        solc = await stack.enter_async_context(
            build_client(
                SOLC_LIST_URL, read_timeout=SOLC_READ_TIMEOUT, transport=transport
            )
        )
        yield Services(
            github=GitHubApi(github, env.github_repository),
            certora=CertoraApi(
                certora,
                OidcTokenSource(
                    oidc,
                    env.actions_id_token_request_url,
                    env.actions_id_token_request_token,
                ),
                f"{certora_url}/ci/github",
            ),
            solc=SolcSource(solc),
        )
