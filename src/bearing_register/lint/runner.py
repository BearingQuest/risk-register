"""Run lint on a register folder: load it, run every rule's check, sort and count."""

from pathlib import Path

from bearing_register.lint.registry import RULES
from bearing_register.lint.report import Finding, LintResult
from bearing_register.register import finding_order, load_register


def lint(root: Path) -> LintResult:
    """Findings in one order, the one `load_register` uses for its problems: the config files,
    then the records by type, path, line and code. Raises `RegisterFsError` if `root` can't be
    opened."""
    loaded = load_register(root)
    findings = [
        Finding(problem.code, problem.path, problem.line, problem.field, problem.kind)
        for problem in loaded.problems
    ]
    for rule in RULES.values():
        findings.extend(rule.check(loaded))
    findings.sort(key=lambda found: finding_order(found.path, found.line, found.code))
    return LintResult.of(tuple(findings), loaded.checked)


def exit_status(result: LintResult) -> int:
    """R36: errors fail the check; warnings never do."""
    return 1 if result.errors else 0
