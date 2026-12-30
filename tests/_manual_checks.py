"""What the manual's command, screen and diagram tests check (R114, R116).

Each check takes the text it reads, so a test can show it noticing a planted fault. No network,
and nothing is run: the commands come from the Typer app, the screen text from the string
constants under `src/bearing_register/`, the moves from `core/lifecycle.py`.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import typer.main
from _markdown import fences

from bearing_register.cli import app
from bearing_register.core.ids import RecordType
from bearing_register.core.lifecycle import TIERS, allowed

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
UNCHECKED_BLOCKS: Mapping[str, str] = {
    "how-to/check-the-register.md#3": "only the totals line, which is built from counts",
}

MIN_FRAGMENT = 8
_SEPARATORS = re.compile(r"&&|\|\||;|\|")
_PLACEHOLDER = re.compile(r"<[^>]*>")
_SHELL_WORD = re.compile(r"^\s*(?:\$\s+)?(?:uv run (?:--project \S+ )?)?(?=brg\b)")
_BRG = re.compile(r"\bbrg\b")
_TOKEN = re.compile(r"--[\w-]+|[A-Za-z0-9][\w.-]*")
_FRAGMENT_SPLIT = re.compile(r"^\s*\d+\.\s|<[^>]*>|: | · |\s{2,}| \(y/n\)")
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


def string_constants(src: Path = SRC) -> str:
    """Every string constant in the package, apart from docstrings, joined by NUL so that a
    fragment can't match across two of them."""
    found: set[str] = set()
    for path in sorted(src.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                first = node.body[0] if node.body else None
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                    docstrings.add(id(first.value))
        found.update(
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        )
    return "\x00".join(sorted(found))


def fragments(line: str) -> list[str]:
    """The parts of a screen line worth checking: not what the person typed (after ` » `), not a
    `<placeholder>`, not a menu number, and nothing shorter than MIN_FRAGMENT."""
    text = line.split(" » ", 1)[0]
    parts = (part.strip().rstrip(":").strip() for part in _FRAGMENT_SPLIT.split(text))
    return [part for part in parts if len(part) >= MIN_FRAGMENT]


def screen_problems(
    texts: Mapping[str, str], haystack: str, unchecked: Mapping[str, str] = UNCHECKED_BLOCKS
) -> list[str]:
    """Every fragment of every `text` block occurs in a string constant in the package, and no
    block passes because it has nothing to check."""
    problems = [
        f"{block} is unchecked with no reason" for block, why in unchecked.items() if not why
    ]
    for name, text in texts.items():
        blocks = [block for block in fences(text) if block.info == "text"]
        for number, block in enumerate(blocks, start=1):
            checked = 0
            for offset, line in enumerate(block.lines, start=1):
                for fragment in fragments(line):
                    checked += 1
                    if fragment not in haystack:
                        problems.append(
                            f"{name}:{block.line + offset}: not in the package: {fragment}"
                        )
            if not checked and f"{name}#{number}" not in unchecked:
                problems.append(f"{name}#{number} has no fragment long enough to check")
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
