import pytest

from certora_run_action.configs import (
    common_prefix,
    configurations_hash,
    job_message,
    job_name_hash,
    normalize_configurations,
    run_dir_hash,
    split_words,
)
from certora_run_action.errors import InputError

# The expected values are the output of the v2 Bash action for the same input.
MULTI_RAW = (
    "  certora/confs/b.conf  \n\n# a comment\n  # indented comment\n"
    "certora/confs/a.conf --rule x\ncertora/confs/b.conf\n"
    "certora/confs/a.conf --rule x\n"
)

GOLDEN = [
    pytest.param(
        MULTI_RAW,
        ["certora/confs/a.conf --rule x", "certora/confs/b.conf"],
        "8dc045a0939b454ad7578884b2e9aad7",
        "certora/confs/",
        id="multi",
    ),
    pytest.param(
        "certora/confs/only.conf",
        ["certora/confs/only.conf"],
        "22f05b02064122023f1ef1a413bbe8bf",
        "certora/confs/",
        id="single_with_dir",
    ),
    pytest.param(
        "only.conf",
        ["only.conf"],
        "8242b6cf4910bdc0364d6c8128891097",
        "",
        id="single_no_dir",
    ),
    pytest.param(
        "certora/conf_x.conf\ncertora/conf_y.conf",
        ["certora/conf_x.conf", "certora/conf_y.conf"],
        "6eafc62d2fc2279f145d95d477bfe854",
        "certora/",
        id="shared_word_prefix",
    ),
    pytest.param(
        "a.conf --rule r1\na.conf --rule r2",
        ["a.conf --rule r1", "a.conf --rule r2"],
        "9f2d75885e6551aaa688521c572bec54",
        "a.conf --rule ",
        id="space_prefix",
    ),
]


@pytest.mark.parametrize(("raw", "lines", "digest", "prefix"), GOLDEN)
def test_golden_configurations(
    raw: str, lines: list[str], digest: str, prefix: str
) -> None:
    normalized = normalize_configurations(raw)
    assert normalized == lines
    assert configurations_hash(normalized) == digest
    assert common_prefix(normalized) == prefix


def test_golden_other_hashes() -> None:
    assert job_name_hash("Verified Rules") == "f89e001a8e44f3833de185a028a62caa"
    assert (
        run_dir_hash("certora/confs/a.conf --rule x")
        == "30e0ee6d49339a1827e538c96e7501bf"
    )


def test_normalize_empty_input() -> None:
    assert normalize_configurations("") == []
    assert normalize_configurations("\n  \n# c\n") == []


def test_common_prefix_of_no_lines_is_empty() -> None:
    assert common_prefix([]) == ""


def test_common_prefix_needs_a_separator() -> None:
    assert common_prefix(["a.conf", "ab.conf"]) == ""


def test_split_words_handles_quotes() -> None:
    assert split_words("a.conf --msg 'two words' --x \"y z\"") == [
        "a.conf",
        "--msg",
        "two words",
        "--x",
        "y z",
    ]


def test_split_words_rejects_unbalanced_quotes() -> None:
    with pytest.raises(InputError) as info:
        split_words("a.conf --msg 'oops")
    assert info.value.title == "Invalid Configuration"
    assert info.value.message == (
        "Could not parse configuration line (check for unbalanced quotes): "
        "a.conf --msg 'oops"
    )


def test_job_message_without_cut() -> None:
    assert job_message("conf/a.conf --rule r", "conf/", "GH:o/r/abc") == (
        "a.conf --rule r GH:o/r/abc"
    )


def test_job_message_keeps_the_end_and_fits_the_limit() -> None:
    message = job_message("x" * 300 + "END", "", "GH:o/r/abc")
    assert len(message) == 254
    assert message.endswith("END GH:o/r/abc")
