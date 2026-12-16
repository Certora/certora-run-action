from certora_run_action.errors import ActionError


def test_action_error_holds_message_and_title() -> None:
    error = ActionError("text", "Title")
    assert (error.message, error.title, str(error)) == ("text", "Title", "text")
