"""Lint output (R35, R39).

A message is rendered from the rule's own `why` and `fix` text. The only thing taken from a
finding is its place (path and line) and its field name, and the field name only when it is made of
the characters a field path uses. A record's values never get here, so a title, a URL or an email
can't leak into the output. There is no color; the severity word starts every message.
"""

import re
from dataclasses import dataclass

from bearing_register.lint.registry import RULES

# What `load_register` puts in a field path: names, dots, list indexes and the `<key>` mark.
SAFE_FIELD = re.compile(r"[A-Za-z0-9_.\[\]<>]+")
THIS_BRANCH = "this branch"


@dataclass(frozen=True)
class Finding:
    """One rule firing. `path` is None for a finding about the branch as a whole.

    `kind` picks one of the rule's why sentences; it is empty or one of `registry.KINDS`. `other`
    is the path of a second file the finding is about (the closest title, for BRG-W120); a rule's
    sentence shows it with an `{other}` token, escaped like `path`.
    """

    code: str
    path: str | None
    line: int | None = None
    field: str = ""
    kind: str = ""
    other: str | None = None


@dataclass(frozen=True)
class LintResult:
    findings: tuple[Finding, ...]
    errors: int
    warnings: int
    records: int

    @classmethod
    def of(cls, findings: tuple[Finding, ...], records: int) -> LintResult:
        severities = [RULES[finding.code].severity for finding in findings]
        return cls(findings, severities.count("error"), severities.count("warning"), records)


def _plain(text: str) -> str:
    """Escape control and other unprintable characters; a file name is chosen by the author."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in text)


def _place(finding: Finding) -> str:
    if finding.path is None:
        return THIS_BRANCH
    path = _plain(finding.path)
    return f"{path}:{finding.line}" if finding.line else path


def _field(name: str) -> str:
    return f"`{name}`" if SAFE_FIELD.fullmatch(name) else "this file"


def render_finding(finding: Finding) -> str:
    rule = RULES[finding.code]
    variant = rule.variants.get(finding.kind)
    why = variant.why if variant else rule.why
    other = _plain(finding.other) if finding.other is not None else "another file"
    sentence = why.format(field=_field(finding.field), other=other)
    fix = rule.fix_for(finding.kind)
    return f"{rule.severity} {rule.code} {_place(finding)}: {sentence}\n  Fix: {fix}"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def totals(result: LintResult) -> str:
    return (
        f"{_count(result.errors, 'error')}, {_count(result.warnings, 'warning')} "
        f"in {_count(result.records, 'record')} checked"
    )


def render(result: LintResult) -> str:
    return "\n".join([*map(render_finding, result.findings), totals(result)])
