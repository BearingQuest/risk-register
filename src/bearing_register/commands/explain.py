"""`brg explain`: show a lint rule, why it exists and a passing and a failing example (R37)."""

import difflib

import typer

from bearing_register.lint.registry import RESERVED, RULES, Example, GitExample, Rule

# Examples are what the R94 test runs, so they are whole files; long ones are cut on screen.
SHOWN_CHARS = 600


def normalize(text: str) -> str:
    """`e108`, `E108` and `brg-e108` all mean BRG-E108."""
    code = text.strip().upper()
    return code if code.startswith("BRG-") else f"BRG-{code}"


def _history(example: GitExample) -> list[str]:
    """The commits on the default branch, then where HEAD branches off, for an example whose rule
    compares with the default branch."""
    lines = ["  History:"]
    for number, tree in enumerate(example.main, start=1):
        names = ", ".join(path for path in tree if path != "bearing.yaml") or "no record files"
        lines.append(f"    {number}. {example.trunk}: {names}")
    if not example.main:
        lines.append("    no commits")
    elif example.branch_from is None:
        lines.append(f"    HEAD is on {example.trunk}")
    else:
        lines.append(
            f"    HEAD is on a branch cut from commit {example.branch_from + 1} of {example.trunk}"
        )
    if example.require:
        lines.append("    run with --require-baseline")
    return lines


def _example(label: str, files: Example) -> list[str]:
    lines = [f"{label} example:"]
    if isinstance(files, GitExample):
        lines.extend(_history(files))
        lines.append("  Working tree:")
    for path, text in files.items():
        shown = text if len(text) <= SHOWN_CHARS else f"{text[:SHOWN_CHARS]}... (cut for display)\n"
        lines.append(f"  {path}")
        lines.extend(f"    {line}" for line in shown.splitlines())
    return lines


def describe(rule: Rule) -> str:
    lines = [
        f"{rule.code}  {rule.severity}  {rule.title}",
        f"Why: {rule.why.format(field='this field', other='another file')}",
        *(
            f"Why ({kind}): {variant.why.format(field='this field', other='another file')}"
            for kind, variant in rule.variants.items()
        ),
        *([f"Detail: {rule.detail}"] if rule.detail else []),
        f"Fix: {rule.fix}",
        *(f"Fix ({kind}): {variant.fix}" for kind, variant in rule.variants.items() if variant.fix),
        "",
        *_example("Passing", rule.passing),
        "",
        *_example("Failing", rule.failing),
    ]
    for kind, variant in rule.variants.items():
        lines += ["", *_example(f"Failing ({kind})", variant.failing)]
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
        typer.echo(f"{wanted} is reserved. It is not a rule yet.")
        return 0
    # Plain lines, not typer.BadParameter: Typer would draw a Rich panel whose colors and box
    # lines wrap to the terminal width and break the message.
    typer.echo(f"No rule {wanted}.", err=True)
    close = difflib.get_close_matches(wanted, [*RULES, *RESERVED], n=3)
    if close:
        typer.echo(f"Did you mean {', '.join(close)}?", err=True)
    typer.echo("Run `brg explain --list` to see every rule.", err=True)
    raise typer.Exit(2)
