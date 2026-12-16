# Troubleshooting

To find the cause of a problem, read the logs of the workflow run. For more detailed
logs, set the input `debug-level: 2`. Also make sure that the names and the values of
all inputs in the `with` block of the action are correct. GitHub shows no error for an
unknown or misspelled input.

## Permissions Errors

If you get a permissions error, make sure that the job that runs the action has the
required [permissions](../README.md#permissions).

A missing `pull-requests: write` is not an error. The action shows the warning "The
token has no permission to comment on the pull request" and the step passes. Every other
permission error stops the step.

## No Certora Key or Certora Run Application Installation

The error with the title "Certora GitHub Application Integration Missing" means that the
Certora Run Application check failed. Its text is "No Certora key or Certora GitHub App
installation found for this repository". The text uses the old name of the Certora Run
Application. Make sure that:

1. The [Certora Run Application] is installed on the repository.
2. The job has `permissions: id-token: write`. Without it, the action stops earlier with
   the error with the title "Token Retrieval Failed".

## The Prover Jobs Cannot Log In

If the prover jobs cannot log in to Certora, make sure that:

1. Without a key, `cli-version` is empty or 8.22.0 or newer.
2. With a key, the secret reaches the action. See the list below.

If the secret does not reach the action, the cause is usually one of these:

- The repository has no `CERTORAKEY` secret. Add it in the settings of the repository.
  If you use environment secrets, add it to the environment, and make sure that the job
  selects the environment ([GitHub Actions Environment]).
- The workflow does not give the secret to the action. Set the input `certora-key` to
  `${{ secrets.CERTORAKEY }}`.
- The pull request comes from a fork. GitHub gives no secrets to a workflow run for a
  fork. Do not use the trigger `pull_request_target` to get the secrets. It runs the
  code of the fork with the secrets of the repository ([Pull Request Target Security]).
  For a safe pattern, see [Comment-Triggered Runs](#comment-triggered-runs-issue_comment).

## Workflow Fails Because Some Configurations Failed

The step fails with the title "Jobs failed" and the text "Some configurations failed!
Please check the logs." One or more Certora Prover jobs failed to compile or to start. If
one configuration fails to compile, the action submits no job. To find the cause, read
the logs of the jobs. The logs are in the artifact `certora-run-logs-<group ID>-<run ID>`
of the workflow run. The pull request comment links to the run page.

The usual causes are:

- Missing configuration files or incorrect paths in the `configurations` input.
- Missing dependencies or munge steps that the verification needs.

In the synchronous mode, a failed rule also fails the job.

## Workflow Does Not Start

If the workflow does not start at all:

1. Make sure that GitHub Actions are enabled for the repository.
2. Make sure that the workflow already exists in the default branch of the repository
   and that the trigger is correct.
3. Make sure that the workflow file has no syntax errors. The workflow editor of GitHub
   and [actionlint](https://rhysd.github.io/actionlint/) show these errors.

## Comment-Triggered Runs (`issue_comment`)

A comment on a pull request can start a run of the action. A comment on an issue that is
not a pull request stops the action with the error "Not a pull request". Such an issue
has no commit to verify.

An `issue_comment` workflow always runs on the default branch. `github.ref` and
`github.sha` never point at the pull request. The action finds the head commit of the
pull request, but a plain `actions/checkout` checks out the default branch. Check out
the head of the pull request:

```yaml
- uses: actions/checkout@v7
  with:
    ref: refs/pull/${{ github.event.issue.number }}/head
```

`issue_comment` also runs with the token and the secrets of the base repository,
including comments on pull requests from forks. Limit the job to trusted commenters, for
example:

```yaml
if: github.event.issue.pull_request && github.event.comment.author_association == 'MEMBER'
```

[Certora Run Application]: https://github.com/apps/certora-run
[GitHub OIDC]: https://docs.github.com/en/actions/concepts/security/about-security-hardening-with-openid-connect#adding-permissions-settings
[GitHub Actions Environment]: https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/deploy-to-environment
[Pull Request Target Security]: https://securitylab.github.com/resources/github-actions-preventing-pwn-requests/
