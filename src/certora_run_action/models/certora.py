from typing import Literal

from pydantic import SecretStr

from certora_run_action.models import Model


class OidcToken(Model):
    """The answer of the GitHub OIDC token endpoint."""

    value: SecretStr


class VerifyRequest(Model):
    """The body of `POST /v1/github-app/verify`."""

    group_id: str
    commit: str
    pr_number: int | None
    action_ref: str
    replace_comments: bool
    config_hash: str | None
    job_name: str | None
    gh_review: Literal["always", "failure", "never"]
    gh_review_jobs: Literal["all", "failed"]
    auto_rerun_timeouts: bool
    stable_status_name: bool


class ApiResponse(Model):
    """The answer of a `github-app` endpoint of the Certora API."""

    status: str
