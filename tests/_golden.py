"""Golden files for the lint rules: the one place they are read or regenerated."""

from pathlib import Path

import pytest
from _git import clear, repo_with_history

from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.registry import Example, GitExample
from bearing_register.lint.report import LintResult
from bearing_register.lint.runner import lint

GOLDEN = Path(__file__).parent / "golden" / "lint"


BEARING = "mode: live\n"


def write_register(root: Path, files: Example) -> Path:
    """Write an example register under `root` (a tmp_path), never into the repo tree."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def write_linted_register(root: Path, files: Example) -> Path:
    """`write_register` plus a `bearing.yaml` when `files` has none: `brg lint` refuses a folder
    that has no `bearing.yaml`, so a CLI test about other findings writes one."""
    return write_register(root, {"bearing.yaml": BEARING, **files})


def run_example(root: Path, example: Example) -> LintResult:
    """Lint an example register under `root` (a tmp_path).

    A `GitExample` first gets its repository, built by the test helper, and is linted against the
    default branch; any other example is linted on its own, with no comparison.
    """
    if not isinstance(example, GitExample):
        return lint(write_register(root, example))
    repo_with_history(root, example.main, example.branch_from, example.trunk)
    clear(root)  # the working tree is the example, not the commit HEAD was left on
    write_register(root, example)
    return lint(root, BaselineOptions(require=example.require))


def check_golden(request: pytest.FixtureRequest, code: str, output: str) -> None:
    """Fail when `output` differs from tests/golden/lint/<code>.txt; `--update-golden` rewrites."""
    path = GOLDEN / f"{code}.txt"
    if request.config.getoption("--update-golden"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(output + "\n", encoding="utf-8")
    assert path.read_text(encoding="utf-8") == output + "\n", (
        f"{path.name} drifted; review it, then run pytest --update-golden"
    )
