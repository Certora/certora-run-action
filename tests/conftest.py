from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx2
import pytest
import stamina

from certora_run_action.gha import Runtime
from certora_run_action.servers import resolve_server
from certora_run_action.services import Services, open_services
from certora_run_action.settings import RunnerEnv

if TYPE_CHECKING:
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

SECRET = "s3cr3t-value"  # noqa: S105 A fake secret for a test.

Handler = Callable[[httpx2.Request], httpx2.Response]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def _stamina_testing() -> Iterator[None]:
    with stamina.set_testing(True):
        yield


@pytest.fixture
def runtime(tmp_path: Path) -> Runtime:
    return Runtime(tmp_path / "output", tmp_path / "env")


@pytest.fixture
def runner_env(tmp_path: Path) -> RunnerEnv:
    return RunnerEnv.model_validate(
        {
            "github_event_name": "push",
            "github_event_path": str(tmp_path / "event.json"),
            "github_repository": "Certora/example",
            "github_run_id": "42",
            "github_token": SECRET,
            "github_workspace": str(tmp_path / "workspace"),
            "runner_os": "Linux",
            "runner_arch": "X64",
            "runner_temp": str(tmp_path / "temp"),
            "github_output": str(tmp_path / "output"),
            "github_env": str(tmp_path / "env"),
            "actions_id_token_request_url": "https://token.example/oidc?api=1",
            "actions_id_token_request_token": SECRET,
        }
    )


@pytest.fixture
def services_for(
    runner_env: RunnerEnv,
) -> Callable[[Handler], AbstractAsyncContextManager[Services]]:
    def make(handler: Handler) -> AbstractAsyncContextManager[Services]:
        return open_services(
            runner_env, resolve_server("production"), httpx2.MockTransport(handler)
        )

    return make


@pytest.fixture
def action_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Set the input and the runner variables of a normal action run."""
    values = {
        "INPUT_CERTORA_KEY": SECRET,
        "INPUT_CONFIGURATIONS": "a.conf",
        "INPUT_SOLC_VERSIONS": "0.8.0",
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_EVENT_PATH": str(tmp_path / "event.json"),
        "GITHUB_REPOSITORY": "Certora/example",
        "GITHUB_RUN_ID": "42",
        "GITHUB_TOKEN": SECRET,
        "GITHUB_WORKSPACE": str(tmp_path),
        "RUNNER_OS": "Linux",
        "RUNNER_ARCH": "X64",
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "GITHUB_ENV": str(tmp_path / "env"),
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)


@dataclass
class FakeProcess:
    """A stand-in for `asyncio.subprocess.Process`."""

    returncode: int = 0
    stdout: bytes | None = None

    async def communicate(self) -> tuple[bytes | None, None]:
        """Return the standard output."""
        return self.stdout, None
