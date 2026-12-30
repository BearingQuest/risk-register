"""`docs/manual/reference/lint-rules.md`: every lint rule, from the registry.

Each rule has a heading that is its code, so the page can be linked to by `#brg-e104`. The long
examples are left out: `brg explain <code>` prints them.
"""

import bearing_register.lint  # noqa: F401  # importing the package registers every rule
from bearing_register.lint.registry import RULES, Rule
from manualgen.text import escape

HEADER = """# Lint rule reference

This page is generated from the rule registry by `make manual`. Don't edit it by hand. A finding
from `brg lint` names the rule's code; use the code here to see why the rule exists and how to
fix it. `brg explain <code>` shows the same text with a passing and a failing example. How to
read a finding is in [check the register](../how-to/check-the-register.md).
"""

# What `brg explain` puts where a rule's text names the field or the other file.
_FIELD = "this field"
_OTHER = "another file"


def _text(text: str) -> str:
    return escape(text.format(field=_FIELD, other=_OTHER))


def _section(rule: Rule) -> list[str]:
    lines = [
        f"### {rule.code}",
        "",
        escape(rule.title),
        "",
        f"- Severity: {rule.severity}",
        f"- Area: {rule.area}",
        f"- Why: {_text(rule.why)}",
    ]
    lines += [f"- Why ({kind}): {_text(v.why)}" for kind, v in rule.variants.items()]
    if rule.detail:
        lines.append(f"- Detail: {escape(rule.detail)}")
    lines.append(f"- Fix: {escape(rule.fix)}")
    lines += [f"- Fix ({kind}): {escape(v.fix)}" for kind, v in rule.variants.items() if v.fix]
    lines += ["", f"Example: `brg explain {rule.code}`", ""]
    return lines


def render() -> str:
    rules = sorted(RULES.values(), key=lambda rule: rule.code)
    lines = [HEADER]
    for severity, heading in (("error", "Errors"), ("warning", "Warnings")):
        lines += [f"## {heading}", ""]
        for rule in rules:
            if rule.severity == severity:
                lines += _section(rule)
    return "\n".join(lines).rstrip("\n") + "\n"
