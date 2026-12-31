# Local gates. Each recipe line runs in bash with -euo pipefail, and make
# stops at the first line that fails.
SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help
.PHONY: help check audit hooks fields

help: ## List the targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{ printf "  %-14s %s\n", $$1, $$2 }'

# The two pytest calls select exact complements (`-m "not walkthrough"` and `-m walkthrough`), so
# every test runs once. The first runs in parallel with the coverage floor; `-n` is here and not in
# `addopts` so a single test file run by hand, and every pytest a test or the mutation harness
# starts, stays one process. The second plays brg in a real terminal, one scenario at a time (they
# time it and share a workspace), and needs no coverage: the child `brg` processes are not measured.
check: ## Ruff lint, ruff format check, mypy, pytest in parallel with the coverage floor, then the walkthrough
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run pytest -n auto -m "not walkthrough"
	uv run pytest -m walkthrough --no-cov

# The same commands as the pip-audit job in .github/workflows/ci.yml;
# tests/test_hooks.py fails if the two drift apart.
audit: ## pip-audit every package locked in uv.lock
	uv export --locked --format requirements-txt --no-emit-project --quiet --output-file requirements-audit.txt
	uv run --locked pip-audit --strict --disable-pip -r requirements-audit.txt

# CycloneDX SBOM of the runtime dependencies only (R93, R118): no dev group. uv's export is a preview
# feature, so the flag stays. The release workflow copies the file next to the wheel and the sdist.
.PHONY: sbom
sbom: ## Write build/sbom.cdx.json: the runtime dependencies as CycloneDX 1.5
	mkdir -p build
	uv export --locked --format cyclonedx1.5 --no-dev --preview-features sbom-export --quiet --output-file build/sbom.cdx.json

# Builds the wheel and sdist into a clean dist/, installs only the wheel into a fresh environment
# and runs brg from it (needs network: the wheel's dependencies come from PyPI). CI runs this on
# every pull request, because a v* tag can't be moved or deleted.
.PHONY: install-check
install-check: ## Build, install the wheel in a clean environment and run brg from it
	rm -rf dist
	uv build
	bash scripts/install-check.sh dist

hooks: ## Use the committed hooks in .githooks (pre-push runs gitleaks)
	git config core.hooksPath .githooks

fields: ## Regenerate docs/fields.md from the record models
	uv run python -m bearing_register.schema.fieldref > docs/fields.md

# Writes docs/manual/reference/commands.md and lint-rules.md from the Typer app and the rule
# registry; tests/test_manual_generated.py fails when either is out of date.
.PHONY: manual
manual: ## Regenerate docs/manual/reference from the code
	PYTHONPATH=tests uv run python -m manualgen

# Needs a terminal that can open a pseudo-terminal (not the Claude sandbox). Options go in ARGS,
# for example: make walkthrough ARGS="--keep --only 'Ctrl-C'"
.PHONY: walkthrough
walkthrough: ## Play brg init, new, edit and renumber in a real terminal: PASS or FAIL per scenario
	PYTHONPATH=tests uv run python -m walkthrough $(ARGS)

# Not run by `make check` or CI. Each mutant of the file runs alone in its own scratch copy against
# the tests that cover it; exit 0 only if none survived. Needs no terminal. Options go in ARGS, for
# example: make mutate MUTANTS=tests/mutation/mutants/pr16.py ARGS="--timeout 120"
.PHONY: mutate
mutate: ## Run a list of mutants against the tests: make mutate MUTANTS=tests/mutation/mutants/prNN.py
	@test -n "$(MUTANTS)" || { echo "usage: make mutate MUTANTS=tests/mutation/mutants/prNN.py" >&2; exit 2; }
	PYTHONPATH=tests uv run python -m mutation $(MUTANTS) $(ARGS)
