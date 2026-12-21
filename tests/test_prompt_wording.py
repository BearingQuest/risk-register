"""R24: no prompt says "why" or "5-Whys".

A prompt can live anywhere (`triage.GAP_QUESTION` is a constant used by `new.py`), so the scan reads
every string constant in `src/`, f-string parts included, and skips docstrings (they are not shown
to a person at a terminal). The few files whose strings are not prompts are named, with the reason,
and a second test keeps a prompt from being added to one of them.
"""

import ast
import re

import pytest
from test_architecture import src_sources

WORD = re.compile(r"\bwhys?\b", re.IGNORECASE)
METHOD = re.compile(r"\b(?:5|five)[\s-]*whys?\b", re.IGNORECASE)

# Prefixes of paths under src/bearing_register/ whose strings are not prompts.
EXEMPT = {
    "lint/": "a rule's title, why and fix text: the rule's own `why` field",
    "commands/explain.py": "the `Why:` labels of `brg explain`",
    "schema/": "field descriptions, built into docs/fields.md",
}
PROMPTING_CALLS = frozenset({"text", "choice", "confirm"})


def docstring_nodes(tree: ast.AST) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def offences(source: str) -> list[int]:
    """The line of every string constant, outside a docstring, with "why" or "5-Whys" in it."""
    tree = ast.parse(source)
    skip = docstring_nodes(tree)
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in skip
        and (WORD.search(node.value) or METHOD.search(node.value))
    ]


def exempt(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in EXEMPT)


def prompts_a_person(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        asks = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in PROMPTING_CALLS
        )
        imports = isinstance(node, ast.ImportFrom) and node.module == "bearing_register.prompts"
        if asks or imports:
            return True
    return False


def test_no_string_in_src_says_why_or_5_whys_outside_the_named_exceptions() -> None:
    found = {
        f"src/bearing_register/{path}:{line}"
        for path, source in src_sources().items()
        if not exempt(path)
        for line in offences(source)
    }
    assert not found, f"a prompt (or other text) says why or 5-Whys: {sorted(found)}"


def test_the_exempt_names_are_real_and_none_of_those_files_prompts_anyone() -> None:
    sources = src_sources()
    for prefix in EXEMPT:
        matching = [path for path in sources if path.startswith(prefix)]
        assert matching, f"{prefix} matches no file in src/"
        for path in matching:
            assert not prompts_a_person(sources[path]), f"{path} prompts but is exempt"


@pytest.mark.parametrize(
    "text",
    [
        'ask("Why did this happen?")',
        'ask("WHY")',
        'ask("why")',
        'ask("Tell me why: ...")',
        'ask("5-Whys")',
        'ask("5 whys")',
        'ask("5Whys")',
        'ask("Five Whys")',
        'ask("five-why")',
        'ask("the whys")',
        'ask(f"Step {n}: why is that?")',
        'x = "Tell me " "why"',  # one constant to the parser: split literals can't hide the word
    ],
)
def test_the_scan_finds_the_word_and_the_method_name(text: str) -> None:
    assert offences(text)


@pytest.mark.parametrize(
    "text",
    [
        'ask("What led to that?")',
        'ask("Anywhy")',
        'ask("whyever")',
        "why = 1\nask(why)",
        '"""Why this module exists."""\nx = 1',
        'def f():\n    """Why f exists."""\n    return 1',
        'class C:\n    """Why."""',
    ],
)
def test_the_scan_ignores_docstrings_names_and_longer_words(text: str) -> None:
    assert not offences(text)


def test_the_scan_gives_the_line() -> None:
    assert offences('x = 1\n\nask(\n    "why"\n)') == [4]
