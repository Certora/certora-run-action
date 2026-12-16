from typing import TYPE_CHECKING

import pytest

from certora_run_action.errors import ActionError
from certora_run_action.processes import run_process
from tests.conftest import FakeProcess

if TYPE_CHECKING:
    from pytest_mock import MockerFixture

pytestmark = pytest.mark.anyio


async def test_capture_returns_the_output(mocker: MockerFixture) -> None:
    start = mocker.patch(
        "asyncio.create_subprocess_exec",
        return_value=FakeProcess(0, b"abc123\n"),
    )
    assert await run_process("git", "rev-parse", "HEAD", capture=True) == "abc123"
    assert start.call_args.args == ("git", "rev-parse", "HEAD")
    assert start.call_args.kwargs["stdout"] is not None


async def test_without_capture_the_output_goes_to_the_log(
    mocker: MockerFixture,
) -> None:
    start = mocker.patch("asyncio.create_subprocess_exec", return_value=FakeProcess())
    assert await run_process("uv", "tool", "list") == ""
    assert start.call_args.kwargs["stdout"] is None


async def test_failed_process_is_an_action_error(mocker: MockerFixture) -> None:
    mocker.patch("asyncio.create_subprocess_exec", return_value=FakeProcess(2))
    with pytest.raises(ActionError) as info:
        await run_process("uv", "tool", "install", "certora-cli")
    assert info.value.title == "Command failed"
    assert "'uv tool install certora-cli' failed with exit code 2" in info.value.message


async def test_missing_program_is_an_action_error(mocker: MockerFixture) -> None:
    mocker.patch("asyncio.create_subprocess_exec", side_effect=FileNotFoundError("x"))
    with pytest.raises(ActionError) as info:
        await run_process("vyper", "--version")
    assert info.value.title == "Command failed"
    assert info.value.message.startswith("Could not start 'vyper --version'")
