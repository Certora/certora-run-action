import pytest

from certora_run_action.errors import InputError
from certora_run_action.servers import resolve_server


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("vaas-dev", ("vaas-dev", "data-api-dev")),
        ("development", ("vaas-dev", "data-api-dev")),
        ("staging", ("vaas-stg", "data-api-stg")),
        ("vaas-stg", ("vaas-stg", "data-api-stg")),
        ("production", ("prover", "data-api")),
    ],
)
def test_known_servers(name: str, expected: tuple[str, str]) -> None:
    server = resolve_server(name)
    assert (server.subdomain, server.api_subdomain) == expected


def test_unknown_server_is_input_error() -> None:
    with pytest.raises(InputError, match="Unknown server 'other'"):
        resolve_server("other")
