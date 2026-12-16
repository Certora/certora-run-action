import argparse
import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import httpx2
import structlog
from pydantic import ValidationError

from certora_run_action.commands import cancel, run
from certora_run_action.errors import ActionError, InputError
from certora_run_action.gha import Runtime
from certora_run_action.log import configure_logging
from certora_run_action.servers import resolve_server
from certora_run_action.services import Services, open_services
from certora_run_action.settings import CancelInputs, Inputs, RunnerEnv

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

log = structlog.get_logger(__name__)


@asynccontextmanager
async def _session(
    server_name: str,
) -> AsyncIterator[tuple[RunnerEnv, Runtime, Services]]:
    env = RunnerEnv()  # pyright: ignore[reportCallIssue]
    runtime = Runtime(env.github_output, env.github_env)
    async with open_services(env, resolve_server(server_name)) as services:
        yield env, runtime, services


async def _execute(command: str) -> None:
    if command == "cancel":
        cancel_inputs = CancelInputs()  # pyright: ignore[reportCallIssue]
        configure_logging(cancel_inputs.debug_level)
        async with _session(cancel_inputs.server) as (_, _, services):
            await cancel.cancel(cancel_inputs, services)
        return
    inputs = Inputs()  # pyright: ignore[reportCallIssue]
    configure_logging(inputs.debug_level)
    async with _session(inputs.server) as (env, runtime, services):
        await run.run(inputs, env, runtime, services)


def main(argv: list[str] | None = None) -> int:
    """Run one command of the action.

    Args:
        argv: The command-line arguments. The default is `sys.argv[1:]`.

    Returns:
        The exit code: 0 on success, 1 on any error.
    """
    parser = argparse.ArgumentParser(prog="certora-run-action")
    parser.add_argument("command", choices=["run", "cancel"])
    command = parser.parse_args(argv).command
    # Settings can fail to load before the real level is known.
    configure_logging(0)
    try:
        asyncio.run(_execute(command))
    except ActionError as exc:
        Runtime.error(exc.message, exc.title)
    except ValidationError as exc:
        # Use the location and the message only. The input value can be a secret.
        for error in exc.errors():
            location = ".".join(str(part) for part in error["loc"])
            Runtime.error(
                f"{location}: {error['msg']}" if location else error["msg"],
                InputError.title,
            )
    except httpx2.TransportError as exc:
        # Name the scheme, host and path only. The query and the headers can carry secrets.
        url = exc.request.url
        Runtime.error(
            f"The request to {url.scheme}://{url.host}{url.path} failed after the retries.",
            "Network error",
        )
    except Exception:
        log.exception("unexpected error")
        Runtime.error("Unexpected error. The job log has the traceback.")
    else:
        return 0
    return 1
