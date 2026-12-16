from typing import TYPE_CHECKING

import pytest
import structlog

from certora_run_action.log import configure_logging

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture(autouse=True)
def _reset_structlog() -> Iterator[None]:
    yield
    structlog.reset_defaults()


def test_level_zero_logs_info_not_debug(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(0)
    log = structlog.get_logger()
    log.debug("hidden-debug")
    log.info("shown-info")
    out = capsys.readouterr().out
    assert "shown-info" in out
    assert "hidden-debug" not in out


def test_level_one_logs_debug(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(1)
    structlog.get_logger().debug("shown-debug")
    assert "shown-debug" in capsys.readouterr().out


def test_output_has_color_and_no_timestamp(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(0)
    structlog.get_logger().info("event")
    out = capsys.readouterr().out
    assert "\x1b[" in out
    assert "20" not in out.replace("\x1b[", "").split("event")[0].replace("[0m", "")


def _fail() -> None:
    msg = "boom"
    raise RuntimeError(msg)


def test_traceback_does_not_show_local_variables(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(0)
    token = "local-secret-value"  # noqa: S105 A fake secret for a test.
    try:
        _fail()
    except RuntimeError:
        structlog.get_logger().exception("failed")
    out = capsys.readouterr().out
    assert "RuntimeError" in out
    assert token not in out
