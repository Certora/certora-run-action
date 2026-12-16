from typing import TYPE_CHECKING

import httpx2
import pytest

from certora_run_action.commands.cancel import cancel
from certora_run_action.errors import InputError
from certora_run_action.settings import CancelInputs

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    from certora_run_action.services import Services
    from tests.conftest import Handler

pytestmark = pytest.mark.anyio

GROUP_ID = "6f0e4c1a-2f6b-4a53-9d0e-7a1b2c3d4e5f"


def _api(seen: list[httpx2.Request]) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "token.example":
            return httpx2.Response(200, json={"value": "oidc"})
        seen.append(request)
        return httpx2.Response(200, json={"status": "OK", "detail": "no"})

    return handler


async def test_cancel_sends_the_call(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
) -> None:
    seen: list[httpx2.Request] = []
    async with services_for(_api(seen)) as services:
        await cancel(CancelInputs(certora_command=f"cancel {GROUP_ID}"), services)
    assert len(seen) == 1
    assert seen[0].url.path == "/v1/github-app/cancel"
    assert seen[0].url.params["groupId"] == GROUP_ID


@pytest.mark.parametrize(
    "command",
    [
        "cancel",
        f"cancel {GROUP_ID} extra",
        f"verify {GROUP_ID}",
        "cancel not-a-uuid",
        "",
    ],
)
async def test_cancel_rejects_a_bad_command(
    services_for: Callable[[Handler], AbstractAsyncContextManager[Services]],
    command: str,
) -> None:
    seen: list[httpx2.Request] = []
    async with services_for(_api(seen)) as services:
        with pytest.raises(InputError):
            await cancel(
                CancelInputs.model_construct(certora_command=command), services
            )
    assert seen == []
