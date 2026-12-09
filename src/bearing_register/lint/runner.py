"""Run lint on a register folder: load it, turn each problem into a finding, count."""

from pathlib import Path

from bearing_register.lint.report import Finding, LintResult
from bearing_register.register import load_register


def lint(root: Path) -> LintResult:
    """Findings in `load_register`'s order. Raises `RegisterFsError` if `root` can't be opened."""
    loaded = load_register(root)
    findings = tuple(
        Finding(problem.code, problem.path, problem.line, problem.field)
        for problem in loaded.problems
    )
    return LintResult.of(findings, loaded.checked)


def exit_status(result: LintResult) -> int:
    """R36: errors fail the check; warnings never do."""
    return 1 if result.errors else 0
