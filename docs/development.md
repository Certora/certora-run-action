# Development guide

The action is a Python package in `src/certora_run_action`. `action.yml` runs the
package with `uv run`, so the runtime libraries come from `uv.lock`.

## Setup

You need Python 3.14 and [uv]. Then run:

```bash
make install        # uv sync
uv run prek install # run the lint hooks before each commit
make check          # lint and test
```

With [Nix] and [direnv], `direnv allow` gives you Python, uv, jq and gh from
`flake.nix`. Without direnv, run `nix develop`. Nix is optional.

## Commands

```bash
make check          # lint and test (default)
make fmt            # ruff --fix and ruff format
make lint           # all prek hooks, see .pre-commit-config.yaml
make test           # pytest in parallel, no coverage
make coverage       # pytest with an HTML coverage report
make sec-check      # uv audit of uv.lock
make lock-check     # fail when uv.lock does not match pyproject.toml
```

## Tools

| Concern | Tool |
| --- | --- |
| Package and environment manager | [uv] |
| Build backend | [uv_build] |
| Linter and formatter | [ruff] |
| Type checkers | [mypy] and [pyright] |
| Test runner | [pytest] with pytest-cov, xdist, instafail, mock and timeout |
| Hook runner | [prek] |
| Spell checker | [codespell] |
| Docstring linter | [pydoclint] (Google style) |
| Slot checker | [slotscheck] |
| Workflow checks | [zizmor] and [actionlint] |
| HTTP client | [httpx2] |
| Validation and settings | pydantic and pydantic-settings |
| Retries | [stamina] |
| Logging | [structlog] |

Runtime dependencies are in `[project] dependencies` of `pyproject.toml`. Dev
tools are in `[dependency-groups] dev` ([PEP 735]).

## Before you open a pull request

- `make fmt` gives no diff.
- `make lint` passes.
- `make test` passes.
- `make sec-check` finds no vulnerability.
- `uv.lock` matches `pyproject.toml`. The `uv-lock-check` hook stops the commit if it does not.

## Tests of the action

The `Certora Tests` workflow (`.github/workflows/main.yml`) runs the action on
the configurations in `tests/evm`, `tests/solana`, `tests/sui` and
`tests/soroban`. Each job needs `id-token: write`, and the Certora Run
Application must be installed on the repository. Most jobs log in with the
repository secret `CERTORAKEY`. The jobs `violated_rules`, `verified_rules` and
`verified_rules_hide_review` have no key and log in with GitHub OIDC.

To test a change of the action in another repository, point a workflow to your
branch, for example `uses: <owner>/certora-run-action@<branch>`.

## Dependency updates and security checks

- Dependabot opens a weekly pull request for the Python packages (`uv.lock`),
  the commit SHA pins of the actions and the prek hooks. It does not propose a
  release that is newer than 7 days. `exclude-newer` in `pyproject.toml` must
  have the same value.
- The workflow `security-audit.yml` runs `uv audit` every day on the default
  branch and on the latest release tag. When the audit finds a vulnerability,
  the workflow opens or updates the issue with the label `security-audit` and
  fails the run.
- `make lint` runs zizmor on the workflows, `action.yml` and `api/action.yml`,
  and actionlint on the workflows. In CI, zizmor gets a token and also runs its
  online audits.
- Dependabot does not update the uv version in `action.yml` and
  `api/action.yml` (`with.version` of `setup-uv`). Update it manually to the
  newest uv release that is older than 7 days.

When the audit finds a vulnerability in a release:

1. Update the package. If the fixed release is newer than 7 days, add it to
   `exclude-newer-package` in `pyproject.toml`.
2. Make a new release.
3. Publish a security advisory with the affected releases and the fixed
   release. Users who pin a tag get a Dependabot alert. Users who pin a commit
   SHA see the warning of the action.

[Nix]: https://nixos.org/
[direnv]: https://github.com/direnv/direnv
[uv]: https://docs.astral.sh/uv/
[uv_build]: https://docs.astral.sh/uv/concepts/build-backend/
[ruff]: https://docs.astral.sh/ruff/
[mypy]: https://github.com/python/mypy
[pyright]: https://github.com/microsoft/pyright
[pytest]: https://docs.pytest.org/
[prek]: https://github.com/j178/prek
[codespell]: https://github.com/codespell-project/codespell
[pydoclint]: https://github.com/jsh9/pydoclint
[slotscheck]: https://github.com/ariebovenberg/slotscheck
[zizmor]: https://docs.zizmor.sh
[actionlint]: https://github.com/rhysd/actionlint
[httpx2]: https://github.com/pydantic/httpx2
[stamina]: https://github.com/hynek/stamina
[structlog]: https://www.structlog.org/
[PEP 735]: https://peps.python.org/pep-0735/
