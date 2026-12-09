"""`brg explain`: show a lint rule, why it exists and a passing and a failing example (R37)."""

import difflib

import typer

from bearing_register.lint.registry import RESERVED, RULES, Example, Rule

# Examples are what the R94 test runs, so they are whole files; long ones are cut on screen.
SHOWN_CHARS = 600


def normalize(text: str) -> str:
    """`e108`, `E108` and `brg-e108` all mean BRG-E108."""
    code = text.strip().upper()
    return code if code.startswith("BRG-") else f"BRG-{code}"


def _example(label: str, files: Example) -> list[str]:
    lines = [f"{label} example:"]
    for path, text in files.items():
        shown = text if len(text) <= SHOWN_CHARS else f"{text[:SHOWN_CHARS]}... (cut for display)\n"
        lines.append(f"  {path}")
        lines.extend(f"    {line}" for line in shown.splitlines())
    return lines


def describe(rule: Rule) -> str:
    lines = [
        f"{rule.code}  {rule.severity}  {rule.title}",
        f"Why: {rule.why.format(field='this field')}",
        f"Fix: {rule.fix}",
        "",
        *_example("Passing", rule.passing),
        "",
        *_example("Failing", rule.failing),
    ]
    return "\n".join(lines)


def run(code: str | None, list_rules: bool) -> int:
    if list_rules:
        for rule in RULES.values():
            typer.echo(f"{rule.code}  {rule.severity}  {rule.title}")
        return 0
    if code is None:
        raise typer.BadParameter("give a rule code, or use --list", param_hint="CODE")
    wanted = normalize(code)
    if wanted in RULES:
        typer.echo(describe(RULES[wanted]))
        return 0
    if wanted in RESERVED:
        typer.echo(f"{wanted} is reserved for {RESERVED[wanted]}. It is not a rule yet.")
        return 0
    close = difflib.get_close_matches(wanted, [*RULES, *RESERVED], n=3)
    hint = f" Did you mean {', '.join(close)}?" if close else " Try `brg explain --list`."
    raise typer.BadParameter(f"No rule {wanted}.{hint}", param_hint="CODE")
