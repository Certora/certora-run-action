import asyncio
import shlex
import sys

from certora_run_action.errors import ActionError


async def run_process(*args: str, capture: bool = False) -> str:
    """Run a process and wait for it.

    Args:
        *args: The program and its arguments.
        capture: Whether to return the standard output. If False, the output goes to the
            job log.

    Returns:
        The standard output without surrounding white space, or an empty string.

    Raises:
        ActionError: If the process cannot start or exits with a code other than 0.
    """
    # The child writes to the same descriptors. Flush so that the lines stay in order.
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE if capture else None
        )
    except OSError as exc:
        msg = f"Could not start '{shlex.join(args)}': {exc}"
        raise ActionError(msg, title="Command failed") from exc
    stdout, _ = await process.communicate()
    if process.returncode != 0:
        msg = f"The command '{shlex.join(args)}' failed with exit code {process.returncode}."
        raise ActionError(msg, title="Command failed")
    return stdout.decode().strip() if stdout else ""
