"""Run lint on a register folder: load it, run every rule's check, sort and count."""

from dataclasses import replace
from pathlib import Path

from bearing_register.lint.baseline import BaselineOptions, resolve
from bearing_register.lint.content import read_content
from bearing_register.lint.registry import RULES
from bearing_register.lint.report import Finding, LintResult
from bearing_register.register import RegisterLoad, finding_order, load_register


def lint(root: Path, baseline: BaselineOptions | None = None) -> LintResult:
    """Findings in one order, the one `load_register` uses for its problems: the config files,
    then the records by type, path, line and code. Raises `RegisterFsError` if `root` can't be
    opened.

    With `baseline`, the default branch and HEAD are read through git and the rules that compare
    with them run; without it nothing is compared and no rule reports that the comparison was
    skipped.
    """
    loaded = load_register(root)
    if baseline is not None:
        loaded = with_baseline(root, loaded, baseline)
    return check(loaded)


def with_baseline(root: Path, loaded: RegisterLoad, baseline: BaselineOptions) -> RegisterLoad:
    """`loaded` with the default branch read through git: its record IDs, what they say and the
    settings that loosen a check. `brg lint` and `brg edit` both come through here."""
    return read_content(root, replace(loaded, baseline=resolve(root, loaded.bearing, baseline)))


def check(loaded: RegisterLoad) -> LintResult:
    """The loader's findings plus every rule's, sorted once."""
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
