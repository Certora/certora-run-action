# Certora Run GitHub Action

This repository contains a Certora Run GitHub Action that runs the Certora Prover on your
contracts in parallel and adds the results as a comment on the pull request.

## Usage

Install the [Certora Run Application] on the repository. Then add a job like this one to
your workflow:

```yaml
jobs:
  certora_run_submission:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write
      pull-requests: write   # Optional. Lets the action comment on the pull request.
    steps:
      - uses: actions/checkout@v7
      - uses: Certora/certora-run-action@v2
        with:
          configurations: |-
            tests/evm/conf-verified.conf
            tests/evm/conf-verified.conf --rule monotone --method "counter()"
          solc-versions: 0.7.6 0.8.1
          job-name: "Verified Rules"
```

The job needs no Certora API key. The action logs in with the GitHub OIDC token of the
workflow (see [Authentication](#authentication)). The job also needs no
`env: GITHUB_TOKEN`, because the action uses the token of the job.

The action downloads the Solidity versions and runs `certora-cli` on each configuration
in two phases. First, it compiles all configurations. If one compilation fails, the action
submits no job and the step fails. Then, it submits the jobs to the Certora Prover. If
one job fails to start, the other jobs continue to run, and the step fails.

When the first job finishes, the [Certora Run Application] adds a review with the
results to the pull request and then updates it. When all jobs finish, the application
sets the commit status to `success` or `failure`. The action itself sets no commit
status.

The action caches the Solidity compilers, the Python packages of the action and the
`certora-cli` packages between runs.

Example:

```yaml
# This workflow submits Certora Prover jobs for the configurations. When the action
# submitted all jobs, the Certora Run Application adds a pending commit status. The
# application updates the status with the results and adds a review with a summary to
# the pull request.
# For more information, see https://github.com/Certora/certora-run-action.
name: Certora Prover Submission Workflow

on:
  push:
    branches:
      - main
  pull_request:
    branches:
      - main
  workflow_dispatch:

jobs:
  certora_run_submission:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write
      id-token: write
    steps:
      - name: Checkout repository
        uses: actions/checkout@v7
        with:
          submodules: recursive

      # (Optional) Add installation steps for your project
      - name: Setup Node.js
        uses: actions/setup-node@v6
      - name: Install dependencies
        run: npm install

      # (Optional) Run Certora munge script
      - name: Certora munge
        run: ./certora/scripts/munge.sh

      # Submit verification jobs to Certora Prover
      - name: Submit verification jobs to Certora Prover
        uses: Certora/certora-run-action@v2
        with:
          # Add your configurations as lines, each line is separated.
          # Specify additional options for each configuration by adding them after the configuration.
          configurations: |-
            tests/evm/conf-verified.conf
            tests/evm/conf-verified.conf --rule monotone --method "counter()"
            tests/evm/conf-verified.conf --rule invertible
            tests/evm/conf-verified.conf --method "counter()"
          solc-versions: 0.7.6 0.8.1
          job-name: "Verified Rules"

      # Submit verification jobs to Certora Solana Prover
      - name: Submit verification jobs to Certora Solana Prover
        uses: Certora/certora-run-action@v2
        with:
          working-directory: tests/solana
          # Specify solana ecosystem
          ecosystem: solana
          configurations: |-
            Default.conf
          job-name: "Verified Solana Rules"

      # Submit verification jobs to Certora Sui Prover
      - name: Submit verification jobs to Certora Sui Prover
        uses: Certora/certora-run-action@v2
        with:
          working-directory: tests/sui
          # Specify sui ecosystem
          ecosystem: sui
          configurations: |-
            Default.conf
          job-name: "Verified Sui Rules"

      # Submit verification jobs to Certora Soroban Prover
      - name: Submit verification jobs to Certora Soroban Prover
        uses: Certora/certora-run-action@v2
        with:
          working-directory: tests/soroban
          # Specify Soroban ecosystem
          ecosystem: soroban
          configurations: |-
            Default.conf
          job-name: "Verified Soroban Rules"
```

### Authentication

The prover jobs can log in to Certora in two ways:

| Method | What the workflow sets | Requirements |
|---|---|---|
| [GitHub OIDC] (default) | Nothing | The Certora Run Application on the repository, `permissions: id-token: write`, certora-cli 8.22.0 or newer |
| Certora API key | `certora-key: ${{ secrets.CERTORAKEY }}` | A key in the repository or organization secrets |

If `certora-key` is empty, the jobs log in with GitHub OIDC.

In the default (asynchronous) mode, the action also checks the Certora Run Application
with the GitHub OIDC token before it submits the jobs. For this reason, the asynchronous
mode needs the Certora Run Application and `permissions: id-token: write` also when you
set `certora-key`. Only the [synchronous mode](#synchronous-mode) with `certora-key`
works without them.

A pull request from a fork gets no OIDC token in a public repository. A fork also gets
no secrets, so neither method works for a pull request from a fork. For a pattern that
runs the prover on a fork pull request after a member check, see
[Comment-Triggered Runs](docs/troubleshooting.md#comment-triggered-runs-issue_comment).

### Synchronous mode

We do not recommend this mode. Use it only if you cannot install the Certora Run
Application or give the workflow the `id-token: write` permission.

Set `wait-for-results: true` to make `certoraRun` wait for the prover results. The job
then fails when a rule fails. With `certora-key`, the mode needs only `contents: read`:
no `id-token: write` permission and no Certora Run Application. Without `certora-key`,
the jobs log in with GitHub OIDC, which needs both. The job runs until the prover
finishes, and the action writes a warning that recommends the asynchronous mode with the
Certora Run Application. In this mode, the Certora Run Application does not set a commit
status and does not add a pull request review.

```yaml
jobs:
  certora_run_sync:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
      - uses: Certora/certora-run-action@v2
        with:
          configurations: |-
            tests/evm/conf-verified.conf
          solc-versions: 0.8.1
          certora-key: ${{ secrets.CERTORAKEY }}
          wait-for-results: true
```

### Permissions

| Permission | Required | Use |
|---|---|---|
| `contents: read` | Yes | `actions/checkout` reads the repository |
| `id-token: write` | Yes (not in the synchronous mode with `certora-key`) | The Certora Run Application check, and the login without a key |
| `pull-requests: write` | No | The action comments on the pull request when configurations fail. Without it, the action shows a warning, and the full report is in the log artifact of the run |

The action does not need `statuses: write`. The Certora Run Application sets the commit
status with its own token.

The best practice is to specify permissions at the job level in your workflow file, as
shown in the example above. Then only that job gets the permissions.

### Runners

| Runner | Support |
|---|---|
| GitHub-hosted Linux X64 | Yes |
| GitHub-hosted Linux ARM64 | Yes. Solidity has ARM64 builds only from 0.8.31. An older version in `solc-versions` stops the action with an error |
| macOS | Yes. The action uses the `macosx-amd64` Solidity builds, because there are no macOS ARM64 builds |
| Windows | No. When `solc-versions` is set, the action stops with an "Unsupported runner" error before it downloads Solidity or `certora-cli`. The `evm` ecosystem always needs `solc-versions` |
| Self-hosted | Yes, if the runner can reach the hosts below |

The action downloads files from these hosts:

- `binaries.soliditylang.org`: Solidity.
- `pypi.org` and `files.pythonhosted.org`: the Python packages of the action and
  `certora-cli`.
- GitHub releases: Python and uv, on a cache miss.
- `api.azul.com` and the Azul download links that it returns: the Zulu Java runtime, if
  `install-java` is `true`.

The action also calls the GitHub API, the Certora hosts under `certora.com`, and
`api.osv.dev` (the vulnerability check of the action packages on each run).

### Inputs

General inputs:

- `configurations` - List of configuration files to run. Each line is one configuration. You can add options for a configuration after its file name.
- `certora-key` - API key for Certora Prover (optional). Default is empty. If it is empty, the jobs log in with GitHub OIDC. See [Authentication](#authentication).
- `cli-version` - Version of the `certora-cli` to use (optional). By default, the latest version is used. This action is compatible with versions `7.9.0` and above. Without `certora-key`, the action needs version `8.22.0` or above.
- `cli-release` - Release type of the `certora-cli` to use (optional). Default is `stable`. Options are `stable`, `alpha`, `beta`, or a custom branch name. Everything other than `stable` is only for testing and is not recommended for production use.
- `ecosystem` - Name of the CLI ecosystem. The options are `evm`, `solana`, `soroban`, and `sui`. Default is `evm`.
- `server` - Server to run the tests on (optional). Options are `production`, `staging` and `vaas-dev`. Default is `production`.
- `job-name` - Name of the job (optional). Default is the ID of the job that calls the action (`${{ github.job }}`).
- `install-java` - Install Java for type checking (optional). Default is `true`.
- `compilation-steps-only` - Compile the spec and the code without sending a verification request to the cloud (optional). Default is `false`.
- `comment-fail-only` - Add a report comment to the pull request only when the run fails (optional). Default is `true`.
- `replace-comments` - Replace the earlier comment of this action for the same configurations instead of adding a new comment (optional). Default is `true`.
- `working-directory` - Working directory to run the action in (optional). Default is the root of the repository (`${{ github.workspace }}`).
- `use-hard-links` - Whether to use hard links when copying files (optional). Default is `true`. If you expect to change the files in the run directory while `certoraRun` runs, set this to `false`.
- `use-workspace-dir` - Run all configurations directly in the working directory instead of copying it to an isolated temporary directory per configuration (optional). This can help with jobs that fail because of out-of-memory errors (usually on Solana). If different configurations produce different build outputs, also set `run-serially` to `true`. Then two runs do not write the same build outputs in the shared working directory at the same time. Default is `false`.
- `run-serially` - Run configurations one at a time instead of concurrently (optional). Default is `false`.
- `max-parallel-compiles` - The largest number of configurations that compile at the same time on the runner (optional). `0` means no limit. Lower it if the runner runs out of memory. If `run-serially` is `true`, the limit is 1. Default is the number of CPUs of the runner.
- `max-parallel-submits` - The largest number of configurations that submit to Certora at the same time, from 1 to 20 (optional). If `wait-for-results` is `true`, each submit waits for its job to finish, so this value also limits how many jobs run at the same time. If `run-serially` is `true`, the limit is 1. Default is `5`.
- `debug-level` - Debug level for the action (optional). Default is `0`. Possible values are `0`, `1`, `2`, and `3`. Level 1 adds debug logs of the action. Level 2 and 3 also pass `--debug` to `certoraRun`.
- `gh-review` - When to add a review comment to the pull request. Options are `always`, `failure`, and `never`. Default is `always`.
- `gh-review-jobs` - Which jobs to include in the GitHub review comment. Options are `all`, `failed`. Default is `all`.
- `auto-rerun-timeouts` - Re-run a job that times out with other prover configurations for its ecosystem (optional). The pull request check stays pending while the reruns run. If one rerun succeeds, Certora cancels the other reruns of the job and marks the group as successful. Default is `false`.
- `job-name-as-message-id` - Compute the review comment `message-id` hash from `job-name` instead of the normalized `configurations` list (optional). Default is `false`. This changes which comment the action replaces when `replace-comments` is `true`.
- `stable-status-name` - Name the commit status `certora-run/<configurations hash>` instead of `certora-run/<group ID>` (optional). If set to `true`, a re-run on the same commit updates the same status check, so an old failure does not stay on the pull request. The hash follows `job-name-as-message-id`. If several calls run on one commit with the same configurations (for example, matrix legs that differ only in `solc-versions` or `server`), set a different `job-name` on each call and set `job-name-as-message-id` to `true`. Otherwise the calls share one status check, and each call overwrites the result of the other. Default is `false`.
- `wait-for-results` - `true` turns on the synchronous mode. See [Synchronous mode](#synchronous-mode). Default is `false`.
- `github-token` - The token for the GitHub API (optional). Default is `${{ github.token }}`. If the step sets `env: GITHUB_TOKEN`, that value wins. The action updates only a comment that a bot wrote, so with a personal access token it creates a new comment on each run.

EVM specific inputs (`ecosystem: evm`):

- `solc-versions` - List of Solidity versions to download. The `evm` ecosystem needs this input. The first version in the list is also available as `solc` in the environment of the prover jobs. Each version is available as both `solc<version>` and `solc-<version>`.
- `solc-remove-version-prefix` - Prefix to remove from the Solidity version (optional).
- `vyper-version` - The version of Vyper to install. Can be `latest`, or a specific version like `0.3.3`. If not specified, Vyper is not installed.

Solana specific inputs (`ecosystem: solana`):

- `rust-version` - The version of Rust to install. Default is `stable`, the latest stable version. The minimum supported version is `1.82.0`.
- `rust-additional-versions` - Additional versions of Rust to install, separated by spaces. Example: `1.75 1.79`. Default is empty.
- `certora-sbf-version` - The version of `cargo-certora-sbf` to install. If not specified, the latest version is used.
- `certora-sbf-options` - Additional options to pass to the `cargo certora-sbf` command. You can use it to add flags or configurations for the Certora SBF tool. Default is empty.
- `rust-setup` - Whether to set up Rust for Solana. Default is `true`. If you need more control over the Solana installation or options, you can use the [Certora Rust Setup Action](https://github.com/Certora/rust-setup-action) directly in your workflow.

### What the action changes in your job

- The action writes these variables for the later steps of the job:
  `CERTORA_PR_NUMBER`, `CERTORA_LOG_DIR`, `CERTORA_REPORT_FILE`, `CERTORA_ACTION_REF`,
  `CERTORA_SUBDOMAIN`, `CERTORA_API_SUBDOMAIN`, `CERTORA_CONFIGURATIONS_FILE`,
  `CERTORA_CONFIGURATIONS_HASH`.
- `setup-uv` exports `UV_PYTHON_INSTALL_DIR` and `UV_CACHE_DIR`. The action does not add
  uv or its Python to `PATH`.
- If `install-java` is `true`, `actions/setup-java` installs Java 21 for the job.
- Solidity and the logs are in `$RUNNER_TEMP`. Solidity is on `PATH` only for the prover
  jobs, not for the later steps.

### Results on the pull request

First, the action adds a comment with the details of the run. By default, it adds the
comment only when the run fails (see `comment-fail-only`):

![GitHub PR Comments](/static/comments.png?raw=true "GitHub PR Comments")

Then you can see the live status of the runs:

![GitHub PR Status](/static/status.png?raw=true "GitHub PR Status")

Finally, when the first job finishes, the Certora Run Application adds a review with
the results and updates it:

![GitHub PR Review](/static/reviews.png?raw=true "GitHub PR Review")

## Instructions for AI agents

This section is for an AI coding agent that adds this action to the CI of a repository.
An example request is "add Certora/certora-run-action to our CI". Do the steps in this
order.

1. Find the Certora configuration files. They are JSON5 files with the extension `.conf`,
   often in `certora/conf/`. If you are not sure which files to run, list them and ask
   the user. Do not create a configuration file that the user did not ask for.
2. Find the ecosystem of each configuration file from the contracts that it names:
   `evm` (Solidity or Vyper, the default), `solana`, `sui` or `soroban`. Use one action
   step for each ecosystem.
3. For `evm`, read the `solc`, `solc_map` and `compiler_map` keys of each configuration
   file. Put each Solidity version in `solc-versions`, separated by spaces. A
   configuration without these keys uses `solc`, which is the first version in the list.
4. Make sure that the compiler names match. The action gives each version the names
   `solc<version>` and `solc-<version>`, for example `solc0.8.24`. If the configuration
   files use names without `0.`, for example `solc8.24`, set
   `solc-remove-version-prefix: "0."`.
5. If a configuration file has a `vyper` key, set `vyper-version`.
6. Before the action, add the steps that the build needs. Use `actions/checkout` with
   `submodules: recursive` if the repository has Git submodules. Install the
   dependencies, for example `npm ci` if a configuration names `node_modules` in
   `packages`. A munge script changes the contracts before the verification. If the
   repository has one, run it in a step before the action.
7. Write one line for each configuration file in `configurations`. The path is relative
   to the repository root, or to `working-directory` if you set it. You can add
   `certoraRun` options after the file name, for example `--rule <name>`.
8. Set the permissions on the job: `contents: read`, `id-token: write`, and
   `pull-requests: write` for the comment on the pull request.
9. Use the triggers `pull_request` and `push` on the default branch. Do not use
   `pull_request_target`. It runs the code of a fork with the secrets of the repository.
10. Pin the action to `@v2`. If the repository pins its actions to a commit SHA, pin
    this action to a commit SHA too.
11. Do not set `certora-key` unless the user asks for it. If you set it, use
    `${{ secrets.CERTORAKEY }}`. Never write a key in the workflow file.
12. Do not set `wait-for-results`, `server` or `cli-release` unless the user asks for it.
13. If `actionlint` is available, run it on the workflow file. If `certoraRun` is
    installed, run `certoraRun <file> --compilation_steps_only` for each configuration
    file to make sure that it compiles.
14. Tell the user to install the [Certora Run Application] on the repository. An agent
    cannot do this step. If the user chose a key, also tell the user to add the
    `CERTORAKEY` secret.

Template for the `evm` ecosystem:

```yaml
name: Certora Prover

on:
  pull_request:
  push:
    branches:
      - main
  workflow_dispatch:

jobs:
  certora:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write
      pull-requests: write
    steps:
      - uses: actions/checkout@v7
        with:
          submodules: recursive
      # Add the install steps and the munge step of the repository here.
      - uses: Certora/certora-run-action@v2
        with:
          configurations: |-
            certora/conf/<name>.conf
          solc-versions: <versions from the configuration files>
          job-name: "Certora Prover"
```

## More documentation

- [Troubleshooting](docs/troubleshooting.md): errors of the action and their causes,
  and runs that a comment on a pull request starts.
- [Certora API commands](docs/api.md): a workflow that cancels the jobs of a group.
- [Sui and Soroban setup](docs/ecosystems.md): the tools that the action does not
  install.
- [Changes and migration](docs/changes.md): the changes in v2.11.0 and the migration
  from v1 to v2.

## Security

The action installs its Python packages from a lock file with a hash for each package.
If you pin the action to a commit SHA, you also pin these packages.

GitHub does not send Dependabot alerts for an action that you pin to a commit SHA. For
this reason, the action checks its own packages against the [OSV](https://osv.dev)
vulnerability database on each run. If a package has a known vulnerability, the job
shows a warning annotation. The warning does not stop the job. When you see it, update
the action to the latest release.

We also publish each vulnerability that affects a release as a
[security advisory](https://github.com/Certora/certora-run-action/security/advisories)
of this repository. To get an email for a new advisory, watch the repository and select
"Security alerts".

## Development

The development guide is in [docs/development.md](docs/development.md). It
describes the setup, the quality gates, the dependency updates and the security checks.

[Certora Run Application]: https://github.com/apps/certora-run
[GitHub OIDC]: https://docs.github.com/en/actions/concepts/security/about-security-hardening-with-openid-connect#adding-permissions-settings
