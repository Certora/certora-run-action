from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import httpx2

from certora_run_action.errors import ActionError
from certora_run_action.http import send
from certora_run_action.models.certora import (
    ApiResponse,
    OidcToken,
    VerifyRequest,
)

if TYPE_CHECKING:
    from pydantic import SecretStr

_GH_APP_LINK = "https://github.com/apps/certora-run"
_GH_ACTION_LINK = "https://github.com/Certora/certora-run-action"
_INTEGRATION_TITLE = "Certora GitHub Application Integration Missing"
# The first certora-cli release that reads `CERTORA_GITHUB_OIDC`.
OIDC_MIN_CLI_VERSION = "8.22.0"
_VERIFY_TEXT = (
    "No Certora key or Certora GitHub App installation found for this repository. "
    "Install the Certora GitHub App from https://app.certora.com, or set the "
    "certora-key input. Without a key, the action needs certora-cli "
    f"{OIDC_MIN_CLI_VERSION} or newer."
)
_CANCEL_TEXT = (
    f"There was an issue executing the API call (Please have a look at {_GH_APP_LINK}, "
    f"{_GH_ACTION_LINK})."
)


@dataclass(slots=True)
class OidcTokenSource:
    """Source of the GitHub OIDC tokens.

    Attributes:
        client: Client for the host of `ACTIONS_ID_TOKEN_REQUEST_URL`, or None if the runner gives no URL.
        url: The `ACTIONS_ID_TOKEN_REQUEST_URL` value, or None.
        request_token: The `ACTIONS_ID_TOKEN_REQUEST_TOKEN` value, or None.
    """

    client: httpx2.AsyncClient | None
    url: str | None
    request_token: SecretStr | None
    _cache: dict[str, OidcToken] = field(default_factory=dict, init=False, repr=False)

    async def token(self, audience: str) -> OidcToken:
        """Get the OIDC token for an audience. The source keeps it for the run.

        Args:
            audience: The audience of the token.

        Returns:
            The token.

        Raises:
            ActionError: If the runner gives no request URL or no request token.
            ApiError: If the server answers with an error status after 3 attempts.
        """
        if audience in self._cache:
            return self._cache[audience]
        if self.client is None or self.url is None or self.request_token is None:
            msg = (
                "The runner gives no OIDC token request URL or request token. "
                "The workflow or the job needs `permissions: id-token: write`."
            )
            raise ActionError(msg, title="Token Retrieval Failed")
        response = await send(
            self.client,
            "GET",
            # An absolute URL keeps the query of `ACTIONS_ID_TOKEN_REQUEST_URL`. A base URL drops it.
            httpx2.URL(self.url).copy_merge_params({"audience": audience}),
            attempts=3,
            title="Token Retrieval Failed",
            message="Could not fetch the GitHub OIDC token.",
            headers={
                "Authorization": f"bearer {self.request_token.get_secret_value()}"
            },
        )
        token = OidcToken.model_validate_json(response.content)
        self._cache[audience] = token
        return token


@dataclass(frozen=True, slots=True)
class CertoraApi:
    """The Certora API.

    Attributes:
        client: Client for the Certora API.
        oidc: Source of the OIDC tokens.
        audience: The audience of the OIDC tokens for this API.
    """

    client: httpx2.AsyncClient
    oidc: OidcTokenSource
    audience: str

    async def _send(
        self,
        path: str,
        text: str,
        *,
        body: VerifyRequest | None = None,
        group_id: str | None = None,
    ) -> ApiResponse:
        token = await self.oidc.token(self.audience)
        response = await send(
            self.client,
            "POST",
            path,
            attempts=10,
            title=_INTEGRATION_TITLE,
            message=text,
            headers={"Authorization": f"Bearer {token.value.get_secret_value()}"},
            json=body.model_dump(mode="json") if body is not None else None,
            params={"groupId": group_id} if group_id else None,
        )
        return ApiResponse.model_validate_json(response.content)

    async def verify(self, request: VerifyRequest) -> ApiResponse:
        """Check that the GitHub App works for the repository.

        Args:
            request: The body of the call.

        Returns:
            The answer of the API.

        Raises:
            ApiError: If the server answers with an error status after 10 attempts.
        """
        return await self._send("/v1/github-app/verify", _VERIFY_TEXT, body=request)

    async def cancel(self, group_id: str) -> ApiResponse:
        """Cancel the jobs of a job group.

        Args:
            group_id: The job group to cancel.

        Returns:
            The answer of the API.

        Raises:
            ApiError: If the server answers with an error status after 10 attempts.
        """
        return await self._send(
            "/v1/github-app/cancel", _CANCEL_TEXT, group_id=group_id
        )
