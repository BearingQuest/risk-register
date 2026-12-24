"""Shared setup for the tests of `brg renumber`: a branch that holds R-0001 and an issue linked to
it, while the default branch has taken a different R-0001 meanwhile (BRG-E106).

Both records are written through `brg new`, so the files are in brg's own layout. `main` gets its
R-0001 from a second branch that is merged by fast-forward, as `land` does in the edit tests.
"""

from pathlib import Path

from _git import git
from _new_setup import (
    BRANCH,
    ISSUE_FILE,
    RISK_FILE,
    build_root,
    files,
    go,
    issue_answers,
    seed_risk,
)
from _templates import copy_of, register

from bearing_register.commands.renumber import run
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.runner import lint
from bearing_register.prompts import ScriptedPrompter

RISK_ID = "R-0001"
RISK_PATH = f"risks/{RISK_FILE}"
ISSUE_PATH = f"issues/{ISSUE_FILE}"
NEW_ID = "R-0002"
NEW_RISK_PATH = RISK_PATH.replace("R-0001", NEW_ID)
MAIN_TITLE = "Vendor outage stops billing"
MAIN_PATH = "risks/R-0001-vendor-outage-stops-billing.yaml"

__all__ = ["files"]


def renumber(
    folder: Path, record_id: str = RISK_ID, given: list[str] | None = None, flag: str | None = None
) -> int:
    return run(folder, record_id, flag, ScriptedPrompter(given or []))


def commit_all(folder: Path, message: str = "work") -> None:
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "--allow-empty", "-m", message)


def take_on_main(folder: Path, title: str = MAIN_TITLE) -> None:
    """A different R-0001 reaches `main` from another branch, and HEAD comes back to this one."""
    branch = git(folder, "branch", "--show-current")
    commit_all(folder, "branch work")
    git(folder, "checkout", "--quiet", "main")
    other = f"feat/other-{git(folder, 'rev-list', '--count', 'main')}"
    git(folder, "checkout", "--quiet", "-b", other)
    seed_risk(folder, title)
    commit_all(folder, "other risk")
    git(folder, "checkout", "--quiet", "main")
    git(folder, "merge", "--quiet", "--ff-only", other)
    git(folder, "checkout", "--quiet", branch)


def build_collision(tmp_path: Path) -> Path:
    """HEAD is on a branch with R-0001 and an issue that names it; `main` has another R-0001. Built
    the long way."""
    folder = build_root(tmp_path)
    seed_risk(folder)
    assert go(folder, issue_answers()) == 0
    take_on_main(folder)
    assert git(folder, "branch", "--show-current") == BRANCH
    return folder


def collision(tmp_path: Path) -> Path:
    """`build_collision`'s register, as a copy of one built once (`_templates`)."""
    return copy_of("collision", tmp_path)


register("collision", build_collision, used_by=collision)


def read(folder: Path, path: str) -> str:
    return (folder / path).read_text(encoding="utf-8")


def errors(folder: Path) -> list[str]:
    """The codes of the errors `brg lint --require-baseline` reports, in order."""
    result = lint(folder, BaselineOptions(require=True))
    return [finding.code for finding in result.findings if finding.code.startswith("BRG-E")]


def findings(folder: Path) -> list[tuple[str, str | None]]:
    """Every finding of `brg lint --require-baseline` as (code, path), in output order."""
    result = lint(folder, BaselineOptions(require=True))
    return [(finding.code, finding.path) for finding in result.findings]
