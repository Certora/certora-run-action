PYTHON_SOURCES = src tests
PROJECT = certora-run-action
PACKAGE = certora_run_action

# ============================================================================
# Defaults
# ============================================================================

.PHONY: default
default: check

# Two-phase: prek (every lint, continue-past-failure inside prek) then tests.
# If `lint` fails, `test` does not run — that is the intentional fail-fast at
# the Make boundary. prek has already reported every lint failure by then.
.PHONY: check
check: lint test

.PHONY: check-all
check-all: lint test-all coverage

.PHONY: fmt
fmt: ruff-fix ruff-fmt

# ============================================================================
# Install / Dependency management
# ============================================================================

.PHONY: install
install:
	uv sync --all-extras --all-packages

.PHONY: update
update:
	uv lock -U

.PHONY: update-deps
update-deps:
	uv lock --upgrade
	uv sync

.PHONY: lock
lock:
	uv lock

.PHONY: lock-check
# The target fails if uv.lock does not match pyproject.toml. It does not change files.
lock-check:
	uv lock --check

# ============================================================================
# Linting — Python
# ============================================================================

.PHONY: ruff
ruff:
	uv run ruff check $(PYTHON_SOURCES)

.PHONY: ruff-fix
ruff-fix:
	uv run ruff check --fix $(PYTHON_SOURCES)

.PHONY: ruff-fmt
ruff-fmt:
	uv run ruff format $(PYTHON_SOURCES)

.PHONY: ruff-fmt-check
ruff-fmt-check:
	uv run ruff format --check --diff $(PYTHON_SOURCES)

.PHONY: mypy
mypy:
	uv run mypy src

.PHONY: pyright
pyright:
	uv run pyright

.PHONY: type-check
type-check: mypy pyright

.PHONY: slotscheck
slotscheck:
	uv run slotscheck -m $(PACKAGE)

.PHONY: pydoclint
# Check that docstrings match signatures (Google style); config in pyproject.toml [tool.pydoclint]
pydoclint:
	uv run pydoclint --quiet $(PYTHON_SOURCES)

.PHONY: codespell
# Spell-check sources, docs, and config; ignore-list lives in pyproject.toml [tool.codespell]
codespell:
	uv run codespell

# ============================================================================
# Linting — Aggregate
# ============================================================================

# Canonical lint runner. prek owns every lint (ruff, ruff-fmt, mypy, pyright,
# slotscheck, pydoclint, codespell, uv-lock-check, pre-commit-hooks). Hooks at equal
# priority run in parallel; see .pre-commit-config.yaml for the ladder.
.PHONY: pre-commit
pre-commit:
	uv run prek run --all-files

# Sequential per-tool chain. Kept for local debugging when a developer wants
# to see one tool's output uncluttered. Not used by `make check`.
.PHONY: lint-py
lint-py: ruff ruff-fmt-check type-check slotscheck pydoclint codespell lock-check

# `make lint` is now an alias for `make pre-commit`. pyright and slotscheck
# moved INTO prek (see .pre-commit-config.yaml), so there is nothing to chain
# afterwards. The per-tool targets (mypy, pyright, slotscheck, ruff, ruff-fix,
# ruff-fmt, ruff-fmt-check, pydoclint, codespell) are preserved above for ad-hoc use.
.PHONY: lint
lint: pre-commit

# ============================================================================
# Testing
# ============================================================================

.PHONY: test
test:
	uv run pytest --no-cov -n auto --quiet

.PHONY: test-all
test-all:
	uv run pytest --no-cov --quiet

.PHONY: pytest
pytest:
	uv run pytest

.PHONY: coverage
coverage:
	uv run pytest --cov-report=html --quiet

# ============================================================================
# Build
# ============================================================================

.PHONY: build
build:
	SOURCE_DATE_EPOCH=315532800 uv build

# ============================================================================
# Security / Audit
# ============================================================================

.PHONY: sec-check
sec-check:
	uv audit --locked --preview-features audit

.PHONY: list-outdated
list-outdated:
	@uv pip list --outdated --exclude pip --exclude wheel --exclude setuptools

# ============================================================================
# Clean
# ============================================================================

.PHONY: clean
clean:
	rm -rf .pytest_cache
	rm -rf .mypy_cache
	rm -rf .coverage
	find . -type d -name '__pycache__' | xargs --no-run-if-empty rm -rf
	find . -type d -name '*.egg-info' | xargs --no-run-if-empty rm -rf

.PHONY: cleanall
cleanall: clean
	rm -rf .venv dist .eggs
