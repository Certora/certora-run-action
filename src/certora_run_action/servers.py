from dataclasses import dataclass

from certora_run_action.errors import InputError


@dataclass(frozen=True, slots=True)
class Server:
    subdomain: str
    api_subdomain: str


_DEV = Server("vaas-dev", "data-api-dev")
_STAGING = Server("vaas-stg", "data-api-stg")
_PRODUCTION = Server("prover", "data-api")

_SERVERS = {
    "vaas-dev": _DEV,
    "development": _DEV,
    "staging": _STAGING,
    "vaas-stg": _STAGING,
    "production": _PRODUCTION,
}


def resolve_server(name: str) -> Server:
    """Map the `server` input to the Certora subdomains.

    Args:
        name: Value of the `server` input.

    Returns:
        The subdomains of the server.

    Raises:
        InputError: If the name is not a known server.
    """
    try:
        return _SERVERS[name]
    except KeyError:
        msg = f"Unknown server '{name}'. Use production, staging or vaas-dev."
        raise InputError(msg) from None
