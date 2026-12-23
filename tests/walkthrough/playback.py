"""Runs scenarios: builds each one's folder, plays its runs in a terminal, checks what is left.

One `Workspace` is one walkthrough: a temporary root, the transcript of everything that happened,
and the register the scenarios start from. That register is built once, by playing the first
scenario (a full `brg init`) in the folder the others copy; if that scenario fails, every scenario
that needs the register is reported as not run instead of failing for the same reason again.

Nothing here touches the real home folder or the real git config: the child gets a built
environment with `HOME` inside the temporary root and no git config files, and git itself is run
through `tests/_git.py` (fixed identity per command, no global or system config).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from _canary import TOKEN, never_shown
from _git import git, init_repo
from _proc import run as run_process

from walkthrough.ptydriver import Child, Session, StepFailed, Transcript
from walkthrough.scenarios import (
    BRANCH,
    EMPTY,
    RISK_FILE,
    RISK_MAIN,
    RISK_RUN,
    SCENARIOS,
    SUBFOLDER,
    TEMPLATE_BRANCH,
    Action,
    Command,
    Land,
    Mainline,
    Rewrite,
    Run,
    Scenario,
    slug,
)

SCENARIO_DEADLINE = 120.0  # seconds for one scenario, whatever its steps say
AFTER_TIMEOUT = 60
PASS, FAIL, NOT_RUN = "PASS", "FAIL", "NOT RUN"
SETUP_SCENARIO = SCENARIOS[0]
Spawn = Callable[[list[str], Path, Mapping[str, str]], Child]


@dataclass(frozen=True)
class Outcome:
    name: str
    status: str
    detail: str = ""


def brg_command() -> Path:
    """This checkout's `brg`: the console script next to the running interpreter (what `uv run`
    puts first), so the walkthrough always plays the code in this working tree."""
    beside = Path(sys.executable).parent / "brg"
    if beside.is_file():
        return beside
    found = shutil.which("brg")
    if found is None:
        raise FileNotFoundError("no brg console script: run `uv sync`, then use `uv run`")
    return Path(found)


def child_env(home: Path) -> dict[str, str]:
    """The whole environment of the program under test: nothing of the developer's is passed on
    but PATH (for git), and git reads no config file."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "TERM": "dumb",
        "COLUMNS": "80",
        "NO_COLOR": "1",
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
    }


def snapshot(folder: Path) -> dict[str, bytes]:
    """Every file under `folder` except .git, by relative path."""
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(folder).parts
    }


class Workspace:
    def __init__(
        self,
        root: Path,
        *,
        brg: Path | None = None,
        spawn: Spawn = Child.in_pty,
        transcript_path: Path | None = None,
    ) -> None:
        self.root = root
        self.brg = brg if brg is not None else brg_command()
        self.spawn = spawn
        self.transcript = Transcript()
        self.transcript_path = transcript_path
        self.env = child_env(root / "home")
        (root / "home").mkdir(parents=True, exist_ok=True)
        self.template = root / "template"
        self.risk_template = root / "template-risk"
        self.setup_outcome: Outcome | None = None
        self.risk_outcome: Outcome | None = None

    # -- the register the others start from ---------------------------------------------------

    def build_setup(self) -> Outcome:
        """Play the first scenario in the template folder and commit what it wrote on `main`.
        Played once; later calls return the same outcome."""
        if self.setup_outcome is None:
            init_repo(self.template)
            outcome = self._play(SETUP_SCENARIO, self.template)
            if outcome.status == PASS:
                git(self.template, "add", "--all")
                git(self.template, "commit", "--quiet", "-m", "register")
            self.setup_outcome = outcome
        return self.setup_outcome

    def build_risk_setup(self) -> Outcome:
        """The register with R-0001 (identified) on `main`, made by playing `brg new` in a copy of
        the template. Played once, like the template; it needs the template to have passed."""
        if self.risk_outcome is None:
            if self.build_setup().status != PASS:
                self.risk_outcome = Outcome("setup: R-0001 on main", NOT_RUN, "the template failed")
                return self.risk_outcome
            shutil.copytree(self.template, self.risk_template, symlinks=True)
            git(self.risk_template, "checkout", "--quiet", "-b", "feat/first-risk")
            setup = Scenario("setup: R-0001 on main", TEMPLATE_BRANCH, (RISK_RUN,), (RISK_FILE,))
            outcome = self._play(setup, self.risk_template)
            if outcome.status == PASS:
                _land(self.risk_template, "feat/first-risk")
                git(self.risk_template, "checkout", "--quiet", "main")
            self.risk_outcome = outcome
        return self.risk_outcome

    def run(self, scenario: Scenario) -> Outcome:
        """Play one scenario. A scenario that needs the register is not run if its setup failed."""
        if scenario is SETUP_SCENARIO:
            return self.build_setup()
        if scenario.needs_template and self.build_setup().status != PASS:
            return Outcome(scenario.name, NOT_RUN, "setup failed: the full brg init run")
        if scenario.setup == RISK_MAIN and self.build_risk_setup().status != PASS:
            return Outcome(scenario.name, NOT_RUN, "setup failed: brg new on the template")
        return self._play(scenario, self._folder(scenario))

    # -- one scenario ---------------------------------------------------------------------------

    def _folder(self, scenario: Scenario) -> Path:
        folder = self.root / "scenarios" / slug(scenario.name)
        if scenario.setup == EMPTY:
            init_repo(folder)
        elif scenario.setup == SUBFOLDER:
            init_repo(folder)
            (folder / "sub").mkdir()
        elif scenario.setup == RISK_MAIN:
            shutil.copytree(self.risk_template, folder, symlinks=True)
            git(folder, "checkout", "--quiet", "-b", BRANCH)
        else:
            shutil.copytree(self.template, folder, symlinks=True)
            if scenario.setup == TEMPLATE_BRANCH:
                git(folder, "checkout", "--quiet", "-b", BRANCH)
        return folder

    def _play(self, scenario: Scenario, folder: Path) -> Outcome:
        self.transcript.heading(f"=== {scenario.name} ===")
        before = snapshot(folder)
        deadline = time.monotonic() + SCENARIO_DEADLINE
        try:
            for action in scenario.runs:
                if isinstance(action, Run):
                    # What `unchanged` compares with: the folder as the last run of brg found it,
                    # after any hand edit between runs.
                    before = snapshot(folder)
                self._do(action, folder, deadline)
            self._check_files(scenario, folder, before)
            for command in scenario.after:
                self._play_after(command, folder)
            self._check_canaries(scenario)
        except StepFailed as failure:
            self.transcript.heading(f"!!! FAIL: {failure}")
            return Outcome(scenario.name, FAIL, str(failure))
        else:
            self.transcript.heading("--- passed ---")
            return Outcome(scenario.name, PASS)
        finally:
            self.save()

    def _do(self, action: Action, folder: Path, deadline: float) -> None:
        if isinstance(action, Run):
            self._play_run(action, folder, deadline)
        elif isinstance(action, Command):
            self._play_after(action, folder)
        elif isinstance(action, Land):
            self.transcript.heading("--- land: commit, bring main up to it, new branch ---")
            _land(folder, git(folder, "rev-parse", "--abbrev-ref", "HEAD"))
        elif isinstance(action, Mainline):
            self.transcript.heading(f"--- main takes {action.path} from another branch ---")
            _mainline(folder, action)
        elif isinstance(action, Rewrite):
            self.transcript.heading(f"--- by hand: change {action.path} ---")
            target = folder / action.path
            text = target.read_text(encoding="utf-8")
            if action.old not in text:
                raise StepFailed(f"{action.path} does not hold the text this scenario changes")
            target.write_text(text.replace(action.old, action.new, 1), encoding="utf-8")
        else:
            self.transcript.heading(f"--- by hand: add {action.path} ---")
            target = folder / action.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(action.text, encoding="utf-8")

    def _play_run(self, run: Run, folder: Path, deadline: float) -> None:
        shown = " ".join(("brg", *run.argv))
        self.transcript.heading(f"--- run: {shown} (in {run.cwd}) ---")
        argv = [str(self.brg), *run.argv]
        session = Session(self.spawn(argv, folder / run.cwd, self.env), self.transcript, deadline)
        try:
            for number, step in enumerate(run.steps, start=1):
                try:
                    for pattern in step.expect:
                        session.expect(pattern, step.timeout)
                except StepFailed as failure:
                    raise StepFailed(f"{shown}, step {number}: {failure}") from None
                if step.send is not None:
                    session.send(step.send, secret=step.secret)
            code = session.finish()
            self.transcript.heading(f"--- exit code {code} ---")
            if code != run.exit_code:
                raise StepFailed(
                    f"{shown}: exit code {code}, expected {run.exit_code}\n"
                    f"  the screen showed:\n{session.tail()}"
                )
            for unwanted in run.absent:
                if unwanted in session.screen:
                    raise StepFailed(
                        f"{shown}: the screen showed {unwanted!r}, which must not appear"
                    )
        finally:
            session.abort()

    def _check_files(self, scenario: Scenario, folder: Path, before: dict[str, bytes]) -> None:
        for name in scenario.must_exist:
            if not any(folder.glob(name)):
                raise StepFailed(f"{name} should exist and does not")
        for name in scenario.must_not_exist:
            if any(folder.glob(name)):
                raise StepFailed(f"{name} should not exist and does")
        if scenario.unchanged and snapshot(folder) != before:
            raise StepFailed("a file was written, changed or removed; nothing should have been")

    def _play_after(self, command: Command, folder: Path) -> None:
        shown = " ".join(("brg", *command.argv))
        self.transcript.heading(f"--- after: {shown} ---")
        try:
            done = run_process(
                [str(self.brg), *command.argv],
                cwd=folder,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=AFTER_TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise StepFailed(f"{shown}: did not finish within {AFTER_TIMEOUT}s") from None
        self.transcript.screen(f"{done.stdout}{done.stderr}")
        self.transcript.heading(f"--- exit code {done.returncode} ---")
        lines = done.stdout.strip().splitlines()
        last = lines[-1] if lines else ""
        if done.returncode != command.exit_code or last != command.last_line:
            raise StepFailed(
                f"{shown}: exit code {done.returncode} and last line {last!r}; "
                f"expected {command.exit_code} and {command.last_line!r}"
            )

    def _check_canaries(self, scenario: Scenario) -> None:
        everything = self.transcript.text()
        for canary in scenario.canaries:
            try:
                never_shown(canary, everything)
            except AssertionError:
                raise StepFailed(
                    f"a canary ({TOKEN}...) appeared in what brg printed; "
                    "an answer it should refuse was echoed"
                ) from None

    def save(self) -> None:
        """Write the transcript so far, if there is somewhere to write it."""
        if self.transcript_path is not None:
            self.transcript_path.parent.mkdir(parents=True, exist_ok=True)
            self.transcript_path.write_text(self.transcript.text(), encoding="utf-8")


def _land(folder: Path, previous: str) -> None:
    """Commit the working tree on branch `previous`, bring `main` up to it and branch again."""
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "--allow-empty", "-m", "land")
    git(folder, "checkout", "--quiet", "main")
    git(folder, "merge", "--quiet", "--ff-only", previous)
    git(
        folder,
        "checkout",
        "--quiet",
        "-b",
        f"feat/step-{git(folder, 'rev-list', '--count', 'HEAD')}",
    )


def _mainline(folder: Path, action: Mainline) -> None:
    """Commit the working tree on this branch, commit the file on `main`, and come back here."""
    here = git(folder, "rev-parse", "--abbrev-ref", "HEAD")
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "--allow-empty", "-m", "branch work")
    git(folder, "checkout", "--quiet", "main")
    target = folder / action.path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(action.text, encoding="utf-8")
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "-m", "another branch's record")
    git(folder, "checkout", "--quiet", here)


def selected(only: list[str] | None) -> tuple[Scenario, ...]:
    """The scenarios to run: all of them, or those whose name contains one of the given texts."""
    if not only:
        return SCENARIOS
    return tuple(s for s in SCENARIOS if any(text.lower() in s.name.lower() for text in only))
