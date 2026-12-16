from typing import TYPE_CHECKING

import pytest

from certora_run_action.gha import group
from certora_run_action.log import configure_logging

if TYPE_CHECKING:
    from pathlib import Path

    from certora_run_action.gha import Runtime


def test_set_output_appends_pairs(runtime: Runtime, tmp_path: Path) -> None:
    runtime.set_output("a", "1")
    runtime.set_output("b", "2")
    assert (tmp_path / "output").read_text() == "a=1\nb=2\n"


def test_export(runtime: Runtime, tmp_path: Path) -> None:
    runtime.export("NAME", "value")
    assert (tmp_path / "env").read_text() == "NAME=value\n"


def test_multiline_value_uses_a_random_delimiter(
    runtime: Runtime, tmp_path: Path
) -> None:
    runtime.set_output("report", "line1\nline2")
    runtime.set_output("report", "line1\nline2")
    first, second = _blocks((tmp_path / "output").read_text())
    assert first[2] == "line1\nline2"
    assert first[1] != second[1]


def _blocks(text: str) -> list[tuple[str, str, str]]:
    lines = text.splitlines()
    blocks = []
    for start in range(0, len(lines), 4):
        name, delimiter = lines[start].split("<<")
        assert lines[start + 3] == delimiter
        blocks.append((name, delimiter, "\n".join(lines[start + 1 : start + 3])))
    return blocks


def test_error_escapes_message_and_title(
    runtime: Runtime, capsys: pytest.CaptureFixture[str]
) -> None:
    runtime.error("100%\r\nnext: a,b", "T: a,b")
    first_line = capsys.readouterr().out.splitlines()[0]
    assert first_line == "::error title=T%3A a%2Cb::100%25%0D%0Anext: a,b"


def test_annotations_without_title(
    runtime: Runtime, capsys: pytest.CaptureFixture[str]
) -> None:
    runtime.warning("w")
    lines = [
        line for line in capsys.readouterr().out.splitlines() if line.startswith("::")
    ]
    assert lines == ["::warning::w"]


def test_log_has_no_title_field_without_a_title(
    runtime: Runtime, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(0)
    runtime.error("e")
    assert "title" not in capsys.readouterr().out.replace("::error::e", "")


def test_group_prints_the_markers_also_after_an_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(RuntimeError), group("compile"):
        raise RuntimeError
    assert capsys.readouterr().out == "::group::compile\n::endgroup::\n"
