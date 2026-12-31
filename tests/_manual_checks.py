"""What the manual's command, screen and diagram tests check (R114, R116).

Each check takes the text it reads, so a test can show it noticing a planted fault. No network,
and nothing is run: the commands come from the Typer app, the screen text from the string
constants and f-strings under `src/bearing_register/`, the moves from `core/lifecycle.py`.

The screen check works from the code's side. Every string constant is a line that may be shown, and
every f-string, and every constant with a `{field}`-style hole, is a pattern whose holes match any
text. A line of a `text` block passes when it equals a constant, or matches a pattern with at least
MIN_LITERAL literal characters, or splits at `: ` or ` · ` into parts that do. What it cannot see:
the order of lines, which command prints a line, and the text inside a hole (a path, an ID, a
count, a title). The joins it skips are a menu number, `brg <command>: `, a finding's `error
BRG-E111 <place>: ` and `Fix: ` labels, a trailing prompt colon and ` (y/n)`, and what a person
typed after ` » `. A line that is only `<...>` stands for lines the manual leaves out.
"""

from __future__ import annotations

import ast
import functools
import itertools
import re
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import typer.main
from _markdown import Fence, fences

from bearing_register.cli import app
from bearing_register.core import scales, triage
from bearing_register.core.ids import RecordType, parse_id
from bearing_register.core.lifecycle import TIERS, allowed
from bearing_register.schema.taxonomy import load_taxonomy

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "bearing_register"

type Command = tuple[str, ...]

# The how-to page that shows each command, on a `$ brg ...` line in a code block.
COMMAND_PAGES: Mapping[Command, str] = {
    ("init",): "set-up-a-register.md",
    ("new",): "add-a-record.md",
    ("edit",): "move-a-record-forward.md",
    ("renumber",): "fix-an-id-clash.md",
    ("lint",): "check-the-register.md",
    ("explain",): "check-the-register.md",
    ("evidence", "hash"): "record-evidence.md",
}

# A `text` block with no fragment of MIN_FRAGMENT characters to check is a failure, unless it is
# named here with the reason it can't be checked. A block is `<page>#<n>`, counting `text` blocks.
UNCHECKED_BLOCKS: Mapping[str, str] = {}

MIN_LITERAL = 8
# The functions whose lines `accounted` builds by calling them, with the example register's values.
# Their f-strings are left out as patterns: a pattern would take in a changed word as a value.
BUILDERS = frozenset({"likelihood_line", "impact_line", "match_line", "_span"})
# What the example register holds. brg prints these, but they are the register's values, not text
# in the package: its roles, a record ID and a risk's title.
EXAMPLE_VALUES = frozenset(
    {
        "engineering",
        "security",
        "finance",
        "R-0001",
        "risks[]",
        "Attacker signs in with a stolen password",
    }
)
_SEPARATORS = re.compile(r"&&|\|\||;|\|")
_PLACEHOLDER = re.compile(r"<[^>]*>")
_SHELL_WORD = re.compile(r"^\s*(?:\$\s+)?(?:uv run (?:--project \S+ )?)?(?=brg\b)")
_BRG = re.compile(r"\bbrg\b")
_TOKEN = re.compile(r"--[\w-]+|[A-Za-z0-9][\w.-]*")
_HOLE = re.compile(r"\{[^{}]*\}")
# What a hole in a pattern may hold: a value, not a stretch of sentence: one word, a comma list, or
# two words ("1 error"). A looser hole would let a pattern such as `{a} to under {b}` take in the
# rest of a line and hide a changed word.
VALUE = r"(\S*(?:, \S+)*(?: \S+)?)"
_JOINS = re.compile(r": | \u00b7 | -> ")
_PATH = re.compile(r"[a-z]+/[A-Z]-\d{4}-[a-z0-9-]+\.yaml")
_PREFIXES = (
    re.compile(r"\d+\.\s+"),
    re.compile(r"brg [a-z]+(?: [a-z]+)?: "),
    re.compile(r"(?:error|warning) BRG-[EW]\d{3} (?:this branch|\S+): "),
    re.compile(r"Fix(?: \([a-z]+\))?: "),
)
_OMITTED = re.compile(r"\s*<[^>]*>\s*")
_EDGE = re.compile(r'^\s*(\w+)(?:\["([^"]*)"\])?\s*-->\s*(\w+)(?:\["([^"]*)"\])?\s*$')


def leaf_commands() -> dict[Command, Any]:
    """Every command that does something, by path: `("init",)`, `("evidence", "hash")`."""
    found: dict[Command, Any] = {}

    def walk(group: Any, path: Command) -> None:
        for name, sub in group.commands.items():
            if hasattr(sub, "commands"):
                walk(sub, (*path, name))
            else:
                found[(*path, name)] = sub

    walk(typer.main.get_command(app), ())
    return found


def group_paths(commands: Mapping[Command, Any]) -> set[Command]:
    return {path[:size] for path in commands for size in range(1, len(path))}


def option_names(command: Any) -> set[str]:
    names = {"--help"}
    for param in command.params:
        names.update(name for name in [*param.opts, *param.secondary_opts] if name.startswith("-"))
    return names


def root_options() -> set[str]:
    return option_names(typer.main.get_command(app))


def shows_command(text: str, path: Command) -> bool:
    """Whether a code block has a `$ brg <path>` line."""
    words = r"\s+".join(re.escape(word) for word in path)
    pattern = re.compile(rf"^\s*\$\s+(?:uv run (?:--project \S+ )?)?brg\s+{words}(?:\s|$)")
    return any(pattern.match(line) for block in fences(text) for line in block.lines)


def coverage_problems(
    commands: Mapping[Command, Any], pages: Mapping[Command, str], how_to: Path
) -> list[str]:
    """Every command has a page, every page exists and shows its command."""
    problems = []
    for path in commands:
        if path not in pages:
            problems.append(f"brg {' '.join(path)} is on no how-to page")
    for path, name in pages.items():
        if path not in commands:
            problems.append(f"{name} is listed for brg {' '.join(path)}, which isn't a command")
            continue
        page = how_to / name
        if not page.is_file():
            problems.append(f"{name} doesn't exist")
        elif not shows_command(page.read_text(encoding="utf-8"), path):
            problems.append(f"{name} has no `$ brg {' '.join(path)}` line in a code block")
    return problems


def _check_segment(
    segment: str, commands: Mapping[Command, Any], strict: bool, where: str
) -> list[str]:
    """One `brg ...` stretch of a line: the command it names and the options it gives it."""
    tokens = _TOKEN.findall(_PLACEHOLDER.sub(" ", segment))
    options = [token for token in tokens if token.startswith("--")]
    words = [token for token in tokens if not token.startswith("--")]
    path: Command = ()
    for size in range(len(words), 0, -1):
        if tuple(words[:size]) in commands:
            path = tuple(words[:size])
            break
    if not path:
        if not strict:
            return []
        head = tokens[:1]
        if head and head[0] in root_options():
            return []
        if tuple(words[:1]) in group_paths(commands):
            return [f"{where}: `brg {words[0]}` needs a subcommand"]
        shown = f"brg {words[0]}" if words else "brg"
        return [f"{where}: `{shown}` is not a command"]
    allowed_options = option_names(commands[path])
    return [
        f"{where}: `brg {' '.join(path)}` has no option {option}"
        for option in options
        if option not in allowed_options
    ]


def shown_problems(commands: Mapping[Command, Any], texts: Mapping[str, str]) -> list[str]:
    """Every `brg` command and option in a code block exists in the app.

    A `$ ...` line is strict: its command must exist. Other lines (screen text, diagram labels)
    are checked only where `brg` is followed by a command that exists, so a sentence such as
    "brg did not commit" is left alone.
    """
    problems = []
    for name, text in texts.items():
        for block in fences(text):
            for offset, line in enumerate(block.lines, start=1):
                where = f"{name}:{block.line + offset}"
                strict = bool(re.match(r"^\s*\$\s", line))
                for part in _SEPARATORS.split(line):
                    lead = _SHELL_WORD.match(part)
                    if strict and not lead:
                        continue
                    for stretch in _BRG.split(part)[1:]:
                        problems += _check_segment(stretch, commands, strict, where)
    return problems


type Spans = list[tuple[int, int]]


@functools.cache
def accounted(src: Path = SRC) -> tuple[frozenset[str], tuple[re.Pattern[str], ...]]:
    """The lines the package can print: every string constant (apart from docstrings) and the
    lines the code builds that the example register shows, and a pattern for each f-string and
    each constant with a hole."""
    exact = set(EXAMPLE_VALUES)
    patterns: set[str] = set()
    edges = [Decimal(100000), Decimal(1000000), Decimal(5000000)]
    exact |= {triage.likelihood_line(band) for band in scales.LIKELIHOOD_BANDS}
    exact |= {triage.impact_line(band) for band in scales.impact_bands(*edges)}
    exact |= {f"{item.name} ({item.id})" for item in load_taxonomy()}
    example = triage.RiskChoice(
        parse_id("R-0001"), "Attacker signs in with a stolen password", "moderate", "high"
    )
    exact.add(triage.match_line(example))
    for path in sorted(src.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
        }
        built = {
            id(inner)
            for func in ast.walk(tree)
            if isinstance(func, ast.FunctionDef) and func.name in BUILDERS
            for inner in ast.walk(func)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr) and id(node) not in built:
                # The line is stripped before it is matched, so a pattern's indent goes too.
                pieces = [
                    re.escape(part.value) if isinstance(part, ast.Constant) else VALUE
                    for part in node.values
                ]
                first = node.values[0]
                if isinstance(first, ast.Constant):
                    pieces[0] = re.escape(first.value.lstrip())
                patterns.add("".join(pieces))
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
            ):
                exact |= {node.value, node.value.strip()}
                if _HOLE.search(node.value):
                    patterns.add(VALUE.join(re.escape(p) for p in _HOLE.split(node.value)))
    return frozenset(exact), tuple(re.compile(pattern, re.DOTALL) for pattern in sorted(patterns))


def _literal(match: re.Match[str]) -> Spans:
    """The stretches of a matched line that the pattern fixes, not its holes."""
    spans, at = [], 0
    for group in range(1, (match.re.groups or 0) + 1):
        start, end = match.span(group)
        spans.append((at, start))
        at = end
    return [*spans, (at, match.end())]


def account(text: str, known: tuple[frozenset[str], tuple[re.Pattern[str], ...]]) -> Spans | None:
    """The stretches of `text` that the package fixes, or None if it can't account for it."""
    exact, patterns = known
    if _PATH.fullmatch(text):
        return []
    if text in exact:
        return [(0, len(text))]
    for pattern in patterns:
        match = pattern.fullmatch(text)
        if match and sum(end - start for start, end in _literal(match)) >= MIN_LITERAL:
            return _literal(match)
    cuts = [(m.start(), m.end()) for m in _JOINS.finditer(text)]
    if not cuts:
        return None
    bounds = [(0, 0), *cuts, (len(text), len(text))]
    found: Spans = []
    for (_, start), (end, _) in itertools.pairwise(bounds):
        part = account(text[start:end], known)
        if part is None:
            return None
        found += [(s + start, e + start) for s, e in part]
    return found


def checked_spans(
    line: str, known: tuple[frozenset[str], tuple[re.Pattern[str], ...]]
) -> Spans | None:
    """The stretches of a screen line that the package fixes, in the line's own positions."""
    text = line.split(" » ", 1)[0]
    start = len(text) - len(text.lstrip())
    text = original = text.strip()
    bases, shift = [], start
    for prefix in _PREFIXES:
        match = prefix.match(text)
        if match:
            text, shift = text[match.end() :], shift + match.end()
    bases += [(text, shift), (original, start)]
    for base, at in bases:
        options = [base]
        if base.endswith(":"):
            options += [base[:-1], base[:-1].removesuffix(" (y/n)")]
        for option in options:
            spans = account(option, known)
            if spans is not None:
                return [(s + at, e + at) for s, e in spans]
    return None


def screen_lines(block: Fence) -> list[tuple[int, str]]:
    """The lines of a `text` block that are not blank or omitted: (line number, line)."""
    return [
        (block.line + offset, line)
        for offset, line in enumerate(block.lines, start=1)
        if line.strip() and not _OMITTED.fullmatch(line)
    ]


def screen_problems(
    texts: Mapping[str, str],
    known: tuple[frozenset[str], tuple[re.Pattern[str], ...]],
    unchecked: Mapping[str, str] = UNCHECKED_BLOCKS,
) -> list[str]:
    """Every line of every `text` block is accounted for by the package, and no block passes
    because it has nothing to check."""
    problems = [f"{name} is unchecked with no reason" for name, why in unchecked.items() if not why]
    for name, text in texts.items():
        blocks = [block for block in fences(text) if block.info == "text"]
        for number, block in enumerate(blocks, start=1):
            lines = screen_lines(block)
            if not lines and f"{name}#{number}" not in unchecked:
                problems.append(f"{name}#{number} has nothing to check")
            problems += [
                f"{name}:{at}: not in the package: {line.strip()}"
                for at, line in lines
                if checked_spans(line, known) is None
            ]
    return problems


def risk_edges() -> set[tuple[str, str]]:
    """The moves between two different risk statuses that `allowed` permits."""
    statuses = [status for tier in TIERS[RecordType.RISK] for status in tier]
    return {
        (before, after)
        for before in statuses
        for after in statuses
        if before != after and allowed(RecordType.RISK, before, after)
    }


def diagram_edges(text: str) -> set[tuple[str, str]]:
    """The edges of the Mermaid diagram on a page. A node written `id["a, b or c"]` stands for
    each status in its label, wherever the node appears."""
    block = next(block for block in fences(text) if block.info == "mermaid")
    labels: dict[str, set[str]] = {}
    rows = [match.groups() for line in block.lines if (match := _EDGE.match(line))]
    for left, left_label, right, right_label in rows:
        for node, label in ((left, left_label), (right, right_label)):
            if label:
                labels[node] = set(re.split(r", | or ", label))
    return {
        (before, after)
        for left, _, right, _ in rows
        for before in labels.get(left, {left})
        for after in labels.get(right, {right})
    }


def diagram_problems(text: str) -> list[str]:
    drawn, real = diagram_edges(text), risk_edges()
    return [f"drawn but not allowed: {a} to {b}" for a, b in sorted(drawn - real)] + [
        f"allowed but not drawn: {a} to {b}" for a, b in sorted(real - drawn)
    ]
