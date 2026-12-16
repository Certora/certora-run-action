import pytest
import structlog

from certora_run_action.log import configure_logging
from certora_run_action.settings import Inputs, RunnerEnv
from tests.conftest import SECRET


@pytest.mark.usefixtures("action_env")
def test_secret_is_hidden_in_repr_and_log(capsys: pytest.CaptureFixture[str]) -> None:
    inputs = Inputs()  # pyright: ignore[reportCallIssue]
    env = RunnerEnv()  # pyright: ignore[reportCallIssue]
    configure_logging(0)
    structlog.get_logger().info("loaded", inputs=inputs, env=env)
    out = capsys.readouterr().out
    structlog.reset_defaults()
    assert SECRET not in repr(inputs) + repr(env) + str(inputs) + str(env) + out
