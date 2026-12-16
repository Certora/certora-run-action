import os
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class _ActionInputs(BaseSettings):
    # An optional input that the user leaves out arrives as an empty string.
    model_config = SettingsConfigDict(
        env_prefix="INPUT_", env_ignore_empty=True, frozen=True
    )

    server: str = "production"
    debug_level: int = Field(default=0, ge=0, le=3)


class Inputs(_ActionInputs):
    """The inputs of the action. The action passes them as `INPUT_*` variables."""

    # Without a key, the action uses the GitHub OIDC token.
    certora_key: SecretStr | None = None
    cli_version: str = ""
    cli_release: str = "stable"
    configurations: str
    ecosystem: Literal["evm", "solana", "sui", "soroban"] = "evm"
    solc_versions: str = ""
    solc_remove_version_prefix: str = ""
    job_name: str = ""
    compilation_steps_only: bool = False
    comment_fail_only: bool = True
    replace_comments: bool = True
    use_hard_links: bool = True
    use_workspace_dir: bool = False
    run_serially: bool = False
    # Unset means the number of CPUs of the runner. 0 means no limit.
    max_parallel_compiles: int | None = Field(default=None, ge=0)
    # The upper bound protects the server from too many uploads at the same time.
    max_parallel_submits: int = Field(default=5, ge=1, le=20)
    vyper_version: str = ""
    gh_review: Literal["always", "failure", "never"] = "always"
    gh_review_jobs: Literal["all", "failed"] = "all"
    auto_rerun_timeouts: bool = False
    job_name_as_message_id: bool = False
    stable_status_name: bool = False
    wait_for_results: bool = False

    @property
    def compile_limit(self) -> int:
        """The number of compile processes that can run at the same time.

        Returns:
            1 if `run-serially` is true, otherwise `max-parallel-compiles`, or the number of
            CPUs if that input is unset. The value 0 means no limit.
        """
        if self.run_serially:
            return 1
        if self.max_parallel_compiles is None:
            return os.cpu_count() or 1
        return self.max_parallel_compiles

    @property
    def submit_limit(self) -> int:
        """The number of submit processes that can run at the same time.

        Returns:
            1 if `run-serially` is true, otherwise `max-parallel-submits`.
        """
        return 1 if self.run_serially else self.max_parallel_submits


class CancelInputs(_ActionInputs):
    """The inputs of the `cancel` command of `api/action.yml`."""

    certora_command: str


class RunnerEnv(BaseSettings):
    """The variables that the GitHub Actions runner sets."""

    model_config = SettingsConfigDict(env_ignore_empty=True, frozen=True)

    github_event_name: str
    github_event_path: Path
    github_repository: str
    github_run_id: str
    github_server_url: str = "https://github.com"
    # `GITHUB_TOKEN` wins over the `github-token` input. The token is missing only if the
    # user sets the input to an empty string. GitHub then answers 401.
    github_token: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("github_token", "input_github_token"),
    )
    github_sha: str | None = None
    github_workspace: Path
    github_api_url: str = "https://api.github.com"
    github_action_ref: str = ""
    runner_os: str
    runner_arch: str
    runner_temp: Path
    github_output: Path
    github_env: Path
    actions_id_token_request_url: str | None = None
    actions_id_token_request_token: SecretStr | None = None

    @property
    def run_url(self) -> str:
        """The URL of the page of this workflow run."""
        return f"{self.github_server_url}/{self.github_repository}/actions/runs/{self.github_run_id}"

    @property
    def solc_dir(self) -> Path:
        """The directory for the solc binaries and the links."""
        return self.runner_temp / "certora-solc"

    @property
    def logs_dir(self) -> Path:
        """The base directory for the logs, the report and the configurations file."""
        return self.runner_temp / "certora-logs"
