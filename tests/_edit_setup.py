"""Shared setup for the tests of `brg edit`: a register with a risk on the default branch, HEAD on a
fresh branch, and the answers of each move.

`E202` compares a record's status with the default branch's merge-base, so a second move needs the
first to be on the default branch. `land` does that: it commits the working tree on the branch,
fast-forwards `main` to it and starts the next branch from there.
"""

from pathlib import Path

from _git import git
from _new_setup import RISK_FILE, build_root, seed_risk
from _templates import copy_of, register

from bearing_register.commands.edit import run
from bearing_register.prompts import ScriptedPrompter

RISK_ID = "R-0001"
RISK_PATH = f"risks/{RISK_FILE}"
ACCEPTANCE_PATH = "acceptances/A-0001-accept-the-password-risk.yaml"
ACCEPTANCE = """\
id: A-0001
status: active
risk: R-0001
rationale: "The cost of a fix outweighs the exposure."
decided_on: 2026-12-02
expires_on: 2027-03-02
created: 2026-12-02
"""
BASELINE = "Password policy and a lockout after five tries."
RATIONALE = "The exposure is small and a fix costs more than it saves."
# kind answers: accept, avoid, mitigate, transfer, share
ACCEPT, AVOID, MITIGATE, TRANSFER, SHARE = "1", "2", "3", "4", "5"
# From assessing, the menu is active, closed, superseded. From identified: assessing, closed, ...
NEXT, CLOSED, SUPERSEDED = "1", "2", "3"
TO_ACTIVE = [NEXT, BASELINE, ACCEPT, RATIONALE]


def edit(folder: Path, record_id: str, given: list[str], flag: str | None = None) -> int:
    return run(folder, record_id, flag, ScriptedPrompter(given))


def land(folder: Path) -> None:
    """Commit the working tree on the current branch, bring `main` up to it and branch again."""
    previous = git(folder, "rev-parse", "--abbrev-ref", "HEAD")
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "--allow-empty", "-m", "land")
    git(folder, "checkout", "--quiet", "main")
    git(folder, "merge", "--quiet", "--ff-only", previous)
    number = git(folder, "rev-list", "--count", "HEAD")
    git(folder, "checkout", "--quiet", "-b", f"feat/edit-{number}")


def build_risk_at(tmp_path: Path, status: str = "identified") -> Path:
    """A register whose default branch holds R-0001 at `status`, with HEAD on a new branch, built
    the long way."""
    folder = build_root(tmp_path)
    seed_risk(folder)
    land(folder)
    if status == "identified":
        return folder
    assert edit(folder, RISK_ID, [NEXT, "3"]) == 0  # assessing, identity-and-access
    land(folder)
    if status == "assessing":
        return folder
    assert edit(folder, RISK_ID, TO_ACTIVE) == 0
    land(folder)
    assert status == "active"
    return folder


def risk_at(tmp_path: Path, status: str = "identified") -> Path:
    """`build_risk_at`'s register, as a copy of one built once (`_templates`)."""
    return copy_of(f"risk-{status}", tmp_path)


def _identified(holder: Path) -> Path:
    return build_risk_at(holder)


def _assessing(holder: Path) -> Path:
    folder = copy_of("risk-identified", holder)
    assert edit(folder, RISK_ID, [NEXT, "3"]) == 0  # assessing, identity-and-access
    land(folder)
    return folder


def _active(holder: Path) -> Path:
    folder = copy_of("risk-assessing", holder)
    assert edit(folder, RISK_ID, TO_ACTIVE) == 0
    land(folder)
    return folder


register("risk-identified", _identified, used_by=risk_at)
register("risk-assessing", _assessing, used_by=risk_at)
register("risk-active", _active, used_by=risk_at)


def read(folder: Path, path: str = RISK_PATH) -> str:
    return (folder / path).read_text(encoding="utf-8")


def write(folder: Path, path: str, text: str) -> None:
    target = folder / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def add_field(folder: Path, text: str, path: str = RISK_PATH) -> None:
    """Append a field the way the writer would lay it out (after the fields that come before)."""
    write(folder, path, read(folder, path) + text)
