# Local gates. Each recipe line runs in bash with -euo pipefail, and make
# stops at the first line that fails.
SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help
.PHONY: help check audit hooks fields

help: ## List the targets
	@grep -E '^[a-z0-9]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{ printf "  %-12s %s\n", $$1, $$2 }'

check: ## Ruff lint, ruff format check, mypy, then pytest with the coverage floor
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run pytest

# The same commands as the pip-audit job in .github/workflows/ci.yml;
# tests/test_hooks.py fails if the two drift apart.
audit: ## pip-audit every package locked in uv.lock
	uv export --locked --format requirements-txt --no-emit-project --quiet --output-file requirements-audit.txt
	uv run --locked pip-audit --strict --disable-pip -r requirements-audit.txt

hooks: ## Use the committed hooks in .githooks (pre-push runs gitleaks)
	git config core.hooksPath .githooks

fields: ## Regenerate docs/fields.md from the record models
	uv run python -m bearing_register.schema.fieldref > docs/fields.md

# Needs a terminal that can open a pseudo-terminal (not the Claude sandbox). Options go in ARGS,
# for example: make walkthrough ARGS="--keep --only 'Ctrl-C'"
.PHONY: walkthrough
walkthrough: ## Play brg init and brg new in a real terminal: PASS or FAIL per scenario
	PYTHONPATH=tests uv run python -m walkthrough $(ARGS)

# Not run by `make check` or CI. Each mutant of the file runs alone in its own scratch copy against
# the tests that cover it; exit 0 only if none survived. Needs no terminal. Options go in ARGS, for
# example: make mutate MUTANTS=tests/mutation/mutants/pr16.py ARGS="--timeout 120"
.PHONY: mutate
mutate: ## Run a list of mutants against the tests: make mutate MUTANTS=tests/mutation/mutants/prNN.py
	@test -n "$(MUTANTS)" || { echo "usage: make mutate MUTANTS=tests/mutation/mutants/prNN.py" >&2; exit 2; }
	PYTHONPATH=tests uv run python -m mutation $(MUTANTS) $(ARGS)
