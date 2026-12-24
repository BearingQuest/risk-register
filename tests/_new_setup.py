"""Shared setup for the tests of `brg new`'s issue, finding and Not sure paths: a committed register
with HEAD on a feature branch, the answers of each path, and small readers of what was written."""

from datetime import date
from pathlib import Path

from _git import commit, git, init_repo
from _templates import copy_of, register

from bearing_register.commands.new import run
from bearing_register.errors import PromptCancelledError
from bearing_register.prompts import ScriptedPrompter

TODAY = date(2026, 12, 20)
BRANCH = "feat/new-record"
BEARING = "mode: live\ndefault_branch: main\n"
ROLES = """roles:
  engineering:
    members: [alice-dev]
  security:
    members: [bob-sec]
approvals:
  low: [owning-role]
  medium: [owning-role]
  high: [owning-role]
  critical: [engineering]
governance: engineering
"""
APPETITE = "default:\n  medium_from: 100000\n  high_from: 1000000\n  critical_from: 5000000\n"
CONFIG = {"bearing.yaml": BEARING, "roles.yaml": ROLES, "appetite.yaml": APPETITE}

RISK_TITLE = "Attacker signs in with a stolen password"
RISK_WHAT = (
    "Because staff reuse passwords, an attacker could sign in to the admin console, "
    "so customer data could be exposed."
)
RISK_FILE = "R-0001-attacker-signs-in-with-a-stolen-password.yaml"
ISSUE_TITLE = "Backups failed for three nights"
ISSUE_WHAT = "The nightly backup job failed from 1 to 3 December and nobody was told."
ISSUE_FILE = "I-0001-backups-failed-for-three-nights.yaml"
FINDING_TITLE = "Admin accounts have no second factor"
FINDING_WHAT = "The access review found six admin accounts that sign in with a password only."
FINDING_FILE = "F-0001-admin-accounts-have-no-second-factor.yaml"
CHAIN = ["The restore test was never scheduled", "y"]  # one cause, and someone can act on it

MENU_RISK, MENU_ISSUE, MENU_FINDING, MENU_NOT_SURE = "1", "2", "3", "4"
SCANNER = "4"  # the fourth source


def build_root(tmp_path: Path) -> Path:
    """A register committed on `main`, with HEAD on a feature branch, built the long way."""
    folder = init_repo(tmp_path / "reg")
    commit(folder, CONFIG, "register")
    git(folder, "checkout", "--quiet", "-b", BRANCH)
    return folder


def make_root(tmp_path: Path) -> Path:
    """`build_root`'s register, as a copy of one built once (`_templates`)."""
    return copy_of("root", tmp_path)


register("root", build_root, used_by=make_root)


def files(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): path.read_text(encoding="utf-8")
        for path in sorted(folder.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(folder).parts
    }


def written(folder: Path, kind: str) -> dict[str, str]:
    """The record files in `risks`, `issues` or `findings`, by file name."""
    return {
        name.removeprefix(f"{kind}/"): text
        for name, text in files(folder).items()
        if name.startswith(f"{kind}/")
    }


def go(folder: Path, given: list[str]) -> int:
    return run(folder, TODAY, None, ScriptedPrompter(given))


def risk_answers(title: str = RISK_TITLE, likelihood: str = "3", impact: str = "4") -> list[str]:
    return [MENU_RISK, title, RISK_WHAT, "1", likelihood, impact]


def seed_risk(folder: Path, title: str = RISK_TITLE) -> None:
    """A risk written through `brg new` itself, in the working tree."""
    assert go(folder, risk_answers(title)) == 0


def issue_answers(
    *,
    title: str = ISSUE_TITLE,
    what: str = ISSUE_WHAT,
    occurred: str = "",
    role: str = "1",
    fix_by: str = "",
    ticket: str = "",
    chain: list[str] | None = None,
    link: list[str] | None = None,
) -> list[str]:
    """Every answer of one issue: the menu, four answers, the two optional ones, the chain, the
    link. `link` defaults to the first match."""
    return [
        MENU_ISSUE, title, what, occurred, role, fix_by, ticket,
        *(CHAIN if chain is None else chain),
        *(["1"] if link is None else link),
    ]  # fmt: skip


def finding_answers(
    *,
    title: str = FINDING_TITLE,
    what: str = FINDING_WHAT,
    source: str = "3",
    scanner_id: str | None = None,
    found: str = "",
    role: str = "1",
    fix_by: str = "",
    ticket: str = "",
    chain: list[str] | None = None,
    link: list[str] | None = None,
) -> list[str]:
    """Every answer of one finding. `scanner_id` is asked only for the scanner source."""
    return [
        MENU_FINDING, title, what, source,
        *([scanner_id] if scanner_id is not None else []),
        found, role, fix_by, ticket,
        *(CHAIN if chain is None else chain),
        *(["1"] if link is None else link),
    ]  # fmt: skip


class StopAt(ScriptedPrompter):
    """Answers like a `ScriptedPrompter`, but the person stops (Ctrl-C) at question number `stop`
    (counting from 0). The answers after it are still there, so a command that swallowed the stop
    and carried on would find them and write a file."""

    def __init__(self, answers: list[str], stop: int) -> None:
        super().__init__(answers)
        self._stop = stop
        self._asked = 0

    def _read(self, prompt: str) -> str:
        self._asked += 1
        if self._asked == self._stop + 1:
            self.prompts.append(prompt)
            raise PromptCancelledError("cancelled; nothing was written")
        return super()._read(prompt)
