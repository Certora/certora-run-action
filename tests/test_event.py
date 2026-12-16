import pytest

from certora_run_action.errors import InputError
from certora_run_action.event import EventRef, require_commit_sha, resolve_event
from certora_run_action.models.github import EventPayload

PAYLOAD = EventPayload.model_validate(
    {
        "pull_request": {"number": 7, "head": {"sha": "pr-sha"}},
        "workflow_run": {"head_commit": {"id": "run-sha"}},
        "comment": {"commit_id": "comment-sha"},
        "review": {"commit_id": "review-sha"},
        "issue": {"number": 9, "pull_request": {"url": "https://api/pulls/9"}},
    }
)


@pytest.mark.parametrize(
    ("event_name", "expected"),
    [
        ("pull_request", EventRef("pr-sha", 7, "event")),
        ("push", EventRef("push-sha", None, "event")),
        ("workflow_run", EventRef("run-sha", None, "event")),
        ("commit_comment", EventRef("comment-sha", None, "event")),
        ("issue_comment", EventRef(None, 9, "github_api")),
        ("pull_request_review", EventRef("review-sha", 7, "event")),
        ("pull_request_review_comment", EventRef("comment-sha", 7, "event")),
        ("schedule", EventRef(None, None, "git")),
    ],
)
def test_resolve_event(event_name: str, expected: EventRef) -> None:
    assert resolve_event(event_name, PAYLOAD, "push-sha") == expected


def test_issue_comment_on_an_issue_is_an_error() -> None:
    payload = EventPayload.model_validate({"issue": {"number": 3}})
    with pytest.raises(InputError) as info:
        resolve_event("issue_comment", payload, None)
    assert info.value.title == "Not a pull request"
    assert info.value.message == (
        "issue_comment was raised on an issue, not a pull request, "
        "so there is no commit to verify."
    )


def test_missing_objects_give_no_sha() -> None:
    empty = EventPayload.model_validate({})
    for name in (
        "pull_request",
        "workflow_run",
        "commit_comment",
        "pull_request_review",
    ):
        assert resolve_event(name, empty, None).commit_sha is None


def test_payload_ignores_unknown_fields_and_nulls() -> None:
    payload = EventPayload.model_validate(
        {"action": "opened", "workflow_run": {"head_commit": None}, "issue": None}
    )
    assert payload.workflow_run is not None
    assert payload.workflow_run.head_commit is None


@pytest.mark.parametrize("value", [None, ""])
def test_empty_sha_is_an_error(value: str | None) -> None:
    with pytest.raises(InputError) as info:
        require_commit_sha(value, "push")
    assert info.value.title == "Commit SHA not resolved"
    assert info.value.message == (
        "Could not determine the commit to report against for event 'push'."
    )


def test_sha_passes() -> None:
    assert require_commit_sha("abc", "push") == "abc"
