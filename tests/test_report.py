import pytest

from certora_run_action.report import JobOutcome, build_report, parse_link

LINK = "https://prover.certora.com/output/1/abc?anonymousKey=k"


def test_link_is_the_last_line_that_starts_with_the_text() -> None:
    text = (
        "Follow your job and see verification results at https://a.example/1\n"
        "noise\n"
        "Follow your job and see verification results at https://b.example/2 \n"
        "  Follow your job and see verification results at https://c.example/3\n"
    )
    assert parse_link(text) == "https://b.example/2"


def test_legacy_link_is_the_fallback() -> None:
    text = f"Job submitted, see {LINK} and more\n"
    assert parse_link(text) == LINK


def test_no_link() -> None:
    assert parse_link("nothing here\n") is None


def test_the_link_line_wins_over_the_legacy_link() -> None:
    text = (
        f"{LINK}\nFollow your job and see verification results at https://x.example/z\n"
    )
    assert parse_link(text) == "https://x.example/z"


def test_report_of_the_submit_phase() -> None:
    outcomes = [
        JobOutcome("conf/a.conf --rule r", 0, "conf/a.conf-1.log", LINK),
        JobOutcome("conf/b.conf", 2, "conf/b.conf-2.log"),
        JobOutcome("conf/c.conf", 0, "conf/c.conf-3.log"),
    ]
    report = build_report("name", "gid", outcomes, compile_only=False)
    assert report.total_jobs == 1
    assert report.failed_jobs == 1
    assert report.markdown == (
        "## Certora Run Started (name)\n\n"
        "- Group ID: gid\n\n"
        "| Config | Status | Link | Log File |\n"
        "|--------|--------|------|----------|\n"
        f"| a.conf --rule r | Submitted | [link]({LINK}) | conf/a.conf-1.log |\n"
        "| b.conf | Failed (2) | - | conf/b.conf-2.log |\n"
        "| c.conf | Submitted | - | conf/c.conf-3.log |\n"
        "\n### Certora Run Summary\n\n"
        "- Started 1 jobs\n"
        "- 1 jobs failed\n\n"
    )


@pytest.mark.parametrize("link", [None, LINK])
def test_compile_phase_counts_every_job_that_did_not_fail(link: str | None) -> None:
    outcomes = [JobOutcome("a", 0, "a.log", link), JobOutcome("b", 1, "b.log")]
    report = build_report("n", "g", outcomes, compile_only=True)
    assert (report.total_jobs, report.failed_jobs) == (1, 1)
    assert "| a | Compiled | - | a.log |" in report.markdown


def test_a_job_that_waited_and_passed_has_the_status_passed() -> None:
    outcomes = [
        JobOutcome("a", 0, "a.log", LINK),
        JobOutcome("b", 100, "b.log"),
        JobOutcome("c", 0, "c.log"),
    ]
    report = build_report("n", "g", outcomes, compile_only=False, waited=True)
    assert (report.total_jobs, report.failed_jobs) == (2, 1)
    assert f"| a | Passed | [link]({LINK}) | a.log |" in report.markdown
    assert "| b | Failed (100) | - | b.log |" in report.markdown
    assert "| c | Passed | - | c.log |" in report.markdown
