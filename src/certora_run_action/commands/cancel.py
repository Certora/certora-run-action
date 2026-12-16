from typing import TYPE_CHECKING
from uuid import UUID

import structlog

from certora_run_action.errors import InputError

if TYPE_CHECKING:
    from certora_run_action.services import Services
    from certora_run_action.settings import CancelInputs

log = structlog.get_logger(__name__)


def _parse_command(text: str) -> str:
    parts = text.split()
    if len(parts) != 2 or parts[0] != "cancel":  # noqa: PLR2004 A command and a group ID.
        msg = f'certora-command must be "cancel <group_id>", got {text!r}.'
        raise InputError(msg)
    try:
        group_id = UUID(parts[1])
    except ValueError:
        msg = f"The group ID {parts[1]!r} in certora-command is not a UUID."
        raise InputError(msg) from None
    return str(group_id)


async def cancel(
    inputs: CancelInputs,
    services: Services,
) -> None:
    """Run the `cancel` command.

    Args:
        inputs: The inputs of `api/action.yml`.
        services: The API classes.

    Raises:
        InputError: If `certora-command` is not `cancel <group_id>` with a UUID.
    """
    group_id = _parse_command(inputs.certora_command)
    response = await services.certora.cancel(group_id)
    log.info("cancel done", group_id=group_id, status=response.status)
