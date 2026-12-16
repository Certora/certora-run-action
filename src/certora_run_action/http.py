from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import httpx2
import stamina
import structlog
from pydantic import BaseModel, ValidationError

import certora_run_action
from certora_run_action.errors import ApiError, MissingPermissionError

if TYPE_CHECKING:
    from collections.abc import Mapping

log = structlog.get_logger(__name__)

_RETRY_STATUS_CODES = frozenset(
    {HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.TOO_MANY_REQUESTS}
)


class _ErrorBody(BaseModel):
    detail: str


async def _log_request(request: httpx2.Request) -> None:
    # Log the method and the URL only. The headers carry tokens.
    log.debug("http request", method=request.method, url=str(request.url))


async def _raise_for_status(response: httpx2.Response) -> None:
    await response.aread()
    response.raise_for_status()


def build_client(
    base_url: str,
    *,
    read_timeout: float = 60,
    headers: Mapping[str, str] | None = None,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> httpx2.AsyncClient:
    """Build the HTTP client for one base URL. Only this function creates a client.

    Args:
        base_url: Base URL of the service.
        read_timeout: Read timeout in seconds.
        headers: Extra headers for every request, for example `Authorization`.
        transport: A transport. Only tests set it, with `httpx2.MockTransport`.

    Returns:
        The client. Every HTTP error raises `httpx2.HTTPStatusError` with the body available.
    """
    return httpx2.AsyncClient(
        base_url=base_url,
        headers={
            "User-Agent": f"certora-run-action/{certora_run_action.__version__}",
            **(headers or {}),
        },
        timeout=httpx2.Timeout(read_timeout, connect=10),
        follow_redirects=True,
        event_hooks={"request": [_log_request], "response": [_raise_for_status]},
        transport=transport,
    )


def is_retryable(exc: BaseException) -> bool:
    """Tell whether stamina must retry after this exception.

    Args:
        exc: The exception of the call.

    Returns:
        True for a transport error and for the status 408, 429 and 5xx.
    """
    if isinstance(exc, httpx2.TransportError):
        return True
    if isinstance(exc, httpx2.HTTPStatusError):
        status = exc.response.status_code
        return (
            status in _RETRY_STATUS_CODES or status >= HTTPStatus.INTERNAL_SERVER_ERROR
        )
    return False


# stamina always runs one attempt, so the loop returns or raises. The checkers cannot see it.
async def send(  # type: ignore[return]
    client: httpx2.AsyncClient,
    method: str,
    url: str | httpx2.URL,
    *,
    attempts: int,
    title: str,
    message: str,
    **kwargs: Any,  # noqa: ANN401 The keyword arguments of `httpx2.AsyncClient.request`.
) -> httpx2.Response:  # pyright: ignore[reportReturnType]
    """Send one request and retry it on a transient error.

    Args:
        client: The client from `build_client`.
        method: The HTTP method.
        url: The URL, or the path under the base URL of the client.
        attempts: Number of attempts.
        title: Title of the `ApiError` for an error status.
        message: Start of the message of the `ApiError`. The status and the detail follow.
        **kwargs: Keyword arguments of `httpx2.AsyncClient.request`, for example `json`.

    Returns:
        The response.

    Raises:
        MissingPermissionError: If GitHub answers 403 and names the missing permission in
            the `X-Accepted-GitHub-Permissions` header.
        ApiError: If the server answers with another error status after the attempts. The
            detail is the `detail` field of a JSON body, or the body text.
    """
    try:
        async for attempt in stamina.retry_context(on=is_retryable, attempts=attempts):
            with attempt:
                return await client.request(method, url, **kwargs)
    except httpx2.HTTPStatusError as exc:
        response = exc.response
        try:
            detail = _ErrorBody.model_validate_json(response.content).detail
        except ValidationError:
            detail = response.text
        text = f"{message} Error {response.status_code}: {detail}"
        permission = response.headers.get("X-Accepted-GitHub-Permissions")
        if response.status_code == HTTPStatus.FORBIDDEN and permission:
            raise MissingPermissionError(
                text, title=title, permission=permission
            ) from exc
        raise ApiError(text, title=title) from exc
