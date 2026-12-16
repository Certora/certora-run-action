import httpx2
import pytest
import stamina

from certora_run_action.errors import ApiError
from certora_run_action.http import build_client, is_retryable, send
from tests.conftest import SECRET

pytestmark = pytest.mark.anyio

MSG = "x"


def _status_error(status: int, content: bytes = b"") -> httpx2.HTTPStatusError:
    request = httpx2.Request("POST", "https://api.example/v1/x")
    return httpx2.HTTPStatusError(
        "e",
        request=request,
        response=httpx2.Response(status, content=content, request=request),
    )


async def test_client_settings() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200)

    async with build_client(
        "https://api.example", transport=httpx2.MockTransport(handler)
    ) as client:
        await client.get("/ping")
        assert client.follow_redirects is True
        assert client.timeout == httpx2.Timeout(60, connect=10)
    assert str(seen[0].url) == "https://api.example/ping"
    assert seen[0].headers["User-Agent"].startswith("certora-run-action/")


async def test_error_status_raises_with_body_available() -> None:
    transport = httpx2.MockTransport(
        lambda _: httpx2.Response(422, json={"detail": "bad"})
    )
    async with build_client("https://api.example", transport=transport) as client:
        with pytest.raises(httpx2.HTTPStatusError) as info:
            await client.get("/x")
    assert info.value.response.text == '{"detail":"bad"}'


async def test_request_log_has_no_headers(capsys: pytest.CaptureFixture[str]) -> None:
    from certora_run_action.log import configure_logging

    configure_logging(1)
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200))
    async with build_client(
        "https://api.example",
        headers={"Authorization": f"Bearer {SECRET}"},
        transport=transport,
    ) as client:
        await client.get("/x")
    out = capsys.readouterr().out
    assert "https://api.example/x" in out
    assert SECRET not in out


@pytest.mark.parametrize(
    ("status", "expected"),
    [(408, True), (429, True), (500, True), (503, True), (400, False), (404, False)],
)
def test_is_retryable_status(status: int, expected: bool) -> None:  # noqa: FBT001 A bool parameter of a parametrized test.
    assert is_retryable(_status_error(status)) is expected


def test_is_retryable_transport_and_other_errors() -> None:
    assert is_retryable(httpx2.ConnectError("x")) is True
    assert is_retryable(ValueError("x")) is False


async def test_send_gives_up_after_the_attempts() -> None:
    calls = 0

    def handler(_: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(503)

    transport = httpx2.MockTransport(handler)
    async with build_client("https://api.example", transport=transport) as client:
        with (
            stamina.set_testing(True, attempts=100, cap=True),
            pytest.raises(ApiError),
        ):
            await send(client, "GET", "/x", attempts=3, title="T", message=MSG)
    assert calls == 3


async def test_send_returns_the_response_after_a_retry() -> None:
    answers = [503, 200]

    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(answers.pop(0))

    transport = httpx2.MockTransport(handler)
    async with build_client("https://api.example", transport=transport) as client:
        with stamina.set_testing(True, attempts=3):
            response = await send(
                client, "GET", "/x", attempts=3, title="T", message=MSG
            )
    assert response.status_code == 200
    assert answers == []


async def test_send_does_not_retry_other_errors() -> None:
    calls = 0

    def handler(_: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(404, content=b"Not here")

    transport = httpx2.MockTransport(handler)
    async with build_client("https://api.example", transport=transport) as client:
        with pytest.raises(ApiError) as info:
            await send(client, "GET", "/x", attempts=3, title="T", message=MSG)
    assert calls == 1
    assert (info.value.title, info.value.message) == ("T", "x Error 404: Not here")


async def test_send_reads_the_json_detail() -> None:
    transport = httpx2.MockTransport(
        lambda _: httpx2.Response(422, json={"detail": "bad group"})
    )
    async with build_client("https://api.example", transport=transport) as client:
        with pytest.raises(ApiError) as info:
            await send(client, "GET", "/x", attempts=1, title="T", message=MSG)
    assert info.value.message == "x Error 422: bad group"
