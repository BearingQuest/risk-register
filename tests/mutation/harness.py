"""Run a list of mutants, each alone, in its own scratch copy of the working tree.

The rules (enforced here, not left to the caller):

- Before anything runs, every mutant is checked: its `old` text occurs exactly once in its source
  file, and its source and test files exist inside the root. Any problem refuses the whole run.
- A baseline run of every covering file in a clean scratch copy must pass first.
- Each mutant gets its own scratch copy with PYTHONPATH pointing at it; the package's `__file__`
  must be under the copy. pytest runs with `-x --no-cov -q -p no:xdist` (one process: the mutants
  already run side by side).
- A failing test is CAUGHT; a timeout of a covering-file run is CAUGHT; "no tests selected" is
  SURVIVED; a mutant that gets past its covering files is run once more against the whole suite
  before it counts as SURVIVED. A mutant that stops pytest collecting (or never ran) is an ERROR,
  which is neither, and so is a whole-suite run that times out: the suite has its own, longer
  timeout, and running out of it says nothing about the mutant.
- The working tree is never written: `git status --porcelain` must be the same before and after,
  and the scratch copies are removed at the end.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from _proc import run

from mutation.model import Mutant

CAUGHT = "CAUGHT"
SURVIVED = "SURVIVED"
ERROR = "ERROR"

SUITE_GREEN = "green"
SUITE_RED = "red"
SUITE_TIMED_OUT = "timed out"

DEFAULT_TIMEOUT = 300.0
# The whole suite takes longer than a few covering files (5.6 minutes on a Mac in December 2026),
# so its two runs (is it green, and the re-run of a mutant) have a timeout of their own.
DEFAULT_SUITE_TIMEOUT = 1800.0

PYTEST_OK = 0
PYTEST_FAILED = 1
PYTEST_NO_TESTS = 5

# What a child process is given of this process's environment. Everything else is left out:
# pytest-cov passes COV_CORE_* down, which would send coverage data to the real tree, and a
# PYTHONPATH of `tests` would point a child at the wrong copy.
KEPT_ENVIRONMENT = ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL")

IGNORED_IN_COPY = shutil.ignore_patterns(
    ".git", ".venv", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache", ".coverage*"
)

_FAILED = re.compile(r"^(?:FAILED|ERROR) (\S+)", re.MULTILINE)


@dataclass(frozen=True)
class Target:
    """What is mutated: the tree at `root`, its package under `src`, the whole suite's arguments."""

    root: Path
    package: str = "bearing_register"
    src: str = "src"
    suite: tuple[str, ...] = ("tests",)


@dataclass(frozen=True)
class Verdict:
    name: str
    status: str
    detail: str

    def line(self) -> str:
        return f"{self.status:<8} {self.name}  ({self.detail})"


@dataclass(frozen=True)
class Report:
    verdicts: tuple[Verdict, ...]
    baseline_seconds: float
    seconds: float

    def count(self, status: str) -> int:
        return sum(v.status == status for v in self.verdicts)

    @property
    def exit_status(self) -> int:
        return 0 if self.count(SURVIVED) == 0 and self.count(ERROR) == 0 else 1

    def summary(self) -> str:
        return (
            f"{len(self.verdicts)} mutants: {self.count(CAUGHT)} caught, "
            f"{self.count(SURVIVED)} survived, {self.count(ERROR)} errors\n"
            f"baseline {self.baseline_seconds:.1f}s, total {self.seconds:.1f}s"
        )


class Refused(Exception):
    """The run was refused before any mutant ran (or the working tree changed during it)."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class WrongCode(Exception):
    """The package a child would import is not the one in its scratch copy."""


def default_workers() -> int:
    return max(1, (os.cpu_count() or 2) - 1)


def _inside(root: Path, relative: str) -> Path | None:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        return None
    full = root / path
    if full.is_symlink() or not full.is_file():
        return None
    if not full.resolve().is_relative_to(root.resolve()):
        return None
    return full


def validate(mutants: list[Mutant], target: Target) -> list[str]:
    """Every problem with the list; empty if it may run."""
    problems: list[str] = []
    seen: set[str] = set()
    for m in mutants:
        if m.name in seen:
            problems.append(f"{m.name}: the name is used twice")
        seen.add(m.name)
        if not m.tests:
            problems.append(f"{m.name}: no covering test files")
        for test in m.tests:
            if _inside(target.root, test) is None:
                problems.append(f"{m.name}: {test} is not a file inside the root")
        if not m.old:
            problems.append(f"{m.name}: the text to replace is empty")
        elif m.old == m.new:
            problems.append(f"{m.name}: the replacement is the same as the text")
        source = _inside(target.root, m.source)
        if source is None:
            problems.append(f"{m.name}: {m.source} is not a file inside the root")
        elif m.old:
            found = source.read_text(encoding="utf-8").count(m.old)
            if found != 1:
                problems.append(
                    f"{m.name}: the text to replace is "
                    f"{'not found' if found == 0 else f'found {found} times'} in {m.source}"
                )
    return problems


def _status(root: Path) -> str:
    done = run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        raise Refused(["git status failed: the root must be inside a git working tree"])
    return str(done.stdout)


def _environment(copy: Path, target: Target) -> dict[str, str]:
    env = {key: os.environ[key] for key in KEPT_ENVIRONMENT if key in os.environ}
    env["PYTHONPATH"] = str(copy / target.src)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["NO_COLOR"] = "1"
    env["PY_COLORS"] = "0"
    return env


def check_code_under_test(copy: Path, target: Target, env: dict[str, str]) -> None:
    """Raise WrongCode unless `target.package` imports from inside `copy`."""
    code = f"import {target.package}; print({target.package}.__file__)"
    done = run(
        [sys.executable, "-c", code], cwd=copy, env=env, capture_output=True, text=True, timeout=60
    )
    origin = Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None
    if origin is None or not origin.resolve().is_relative_to(copy.resolve()):
        raise WrongCode(f"{target.package} is not imported from the scratch copy")


@dataclass(frozen=True)
class _Outcome:
    code: int | None  # None: timed out
    first_failure: str


def _pytest(
    copy: Path, target: Target, args: tuple[str, ...], timeout: float, env: dict[str, str]
) -> _Outcome:
    command = [
        sys.executable, "-m", "pytest", "-x", "--no-cov", "-q", "-p", "no:cacheprovider",
        "-p", "no:xdist", f"--rootdir={copy}", *args,
    ]  # fmt: skip
    try:
        done = run(command, cwd=copy, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return _Outcome(None, "")
    found = _FAILED.search(done.stdout)
    return _Outcome(done.returncode, found.group(1) if found else "a test")


class _Run:
    def __init__(self, target: Target, timeout: float, suite_timeout: float, scratch: Path) -> None:
        self.target = target
        self.timeout = timeout
        self.suite_timeout = suite_timeout
        self.scratch = scratch
        self._suite_lock = threading.Lock()
        self._suite_state: str | None = None  # a SUITE_* value, once the suite has been run

    def _copy(self, name: str) -> Path:
        copy = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=self.scratch)) / "tree"
        shutil.copytree(self.target.root, copy, symlinks=True, ignore=IGNORED_IN_COPY)
        return copy

    def _discard(self, copy: Path) -> None:
        shutil.rmtree(copy.parent, ignore_errors=True)

    def baseline(self, mutants: list[Mutant]) -> None:
        files = tuple(dict.fromkeys(test for m in mutants for test in m.tests))
        copy = self._copy("baseline")
        try:
            env = _environment(copy, self.target)
            check_code_under_test(copy, self.target, env)
            outcome = _pytest(copy, self.target, files, self.timeout, env)
        finally:
            self._discard(copy)
        if outcome.code != PYTEST_OK:
            why = {
                None: "timed out",
                PYTEST_FAILED: f"{outcome.first_failure} failed",
                PYTEST_NO_TESTS: "no tests selected",
            }.get(outcome.code, f"pytest exited {outcome.code}")
            raise Refused([f"the baseline run of the covering files did not pass: {why}"])

    def _suite_state_of_a_clean_copy(self) -> str:
        """Whether the whole suite passes in a clean copy (a SUITE_* value). Run once, the first
        time a re-run needs it."""
        with self._suite_lock:
            if self._suite_state is None:
                copy = self._copy("suite")
                try:
                    env = _environment(copy, self.target)
                    outcome = _pytest(copy, self.target, self.target.suite, self.suite_timeout, env)
                finally:
                    self._discard(copy)
                if outcome.code is None:
                    self._suite_state = SUITE_TIMED_OUT
                else:
                    self._suite_state = SUITE_GREEN if outcome.code == PYTEST_OK else SUITE_RED
            return self._suite_state

    def judge(self, mutant: Mutant) -> Verdict:
        try:
            return self._judge(mutant)
        except WrongCode as problem:
            return Verdict(mutant.name, ERROR, str(problem))
        except Exception as problem:  # one broken mutant must not stop the others
            return Verdict(mutant.name, ERROR, f"harness failure: {type(problem).__name__}")

    def _judge(self, mutant: Mutant) -> Verdict:
        copy = self._copy("mutant")
        try:
            path = copy / mutant.source
            path.write_text(
                path.read_text(encoding="utf-8").replace(mutant.old, mutant.new, 1),
                encoding="utf-8",
            )
            env = _environment(copy, self.target)
            check_code_under_test(copy, self.target, env)
            outcome = _pytest(copy, self.target, mutant.tests, self.timeout, env)
            if outcome.code is None:
                return Verdict(mutant.name, CAUGHT, f"timeout after {self.timeout:g}s")
            if outcome.code == PYTEST_FAILED:
                return Verdict(mutant.name, CAUGHT, outcome.first_failure)
            if outcome.code == PYTEST_NO_TESTS:
                return Verdict(mutant.name, SURVIVED, "no tests selected")
            if outcome.code != PYTEST_OK:
                return Verdict(mutant.name, ERROR, f"pytest exited {outcome.code}")
            state = self._suite_state_of_a_clean_copy()
            if state == SUITE_TIMED_OUT:
                return Verdict(
                    mutant.name,
                    ERROR,
                    f"whole-suite baseline timed out after {self.suite_timeout:g}s",
                )
            if state == SUITE_RED:
                return Verdict(mutant.name, SURVIVED, "whole-suite baseline red, no re-run")
            outcome = _pytest(copy, self.target, self.target.suite, self.suite_timeout, env)
            if outcome.code is None:
                return Verdict(
                    mutant.name, ERROR, f"whole suite: timeout after {self.suite_timeout:g}s"
                )
            if outcome.code == PYTEST_FAILED:
                return Verdict(mutant.name, CAUGHT, f"whole suite: {outcome.first_failure}")
            if outcome.code == PYTEST_OK:
                return Verdict(mutant.name, SURVIVED, "past its covering files and the whole suite")
            return Verdict(mutant.name, ERROR, f"whole suite: pytest exited {outcome.code}")
        finally:
            self._discard(copy)


def execute(
    mutants: list[Mutant],
    target: Target,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    suite_timeout: float = DEFAULT_SUITE_TIMEOUT,
    workers: int | None = None,
    say: Callable[[str], None] = lambda line: None,
    scratch_parent: Path | None = None,
) -> Report:
    """Check, baseline, run every mutant; `say` gets one line per finished mutant, as it finishes.

    Raises Refused before any mutant runs (a bad list, a red baseline) or if the working tree
    changed.
    """
    started = time.monotonic()
    problems = validate(mutants, target)
    if problems:
        raise Refused(problems)
    before = _status(target.root)
    # resolved: pytest names a test by its path from the rootdir, which goes wrong through a symlink
    scratch = Path(tempfile.mkdtemp(prefix="brg-mutation-", dir=scratch_parent)).resolve()
    try:
        runner = _Run(target, timeout, suite_timeout, scratch)
        runner.baseline(mutants)
        baseline_seconds = time.monotonic() - started
        verdicts: list[Verdict] = []
        with ThreadPoolExecutor(
            max_workers=min(workers or default_workers(), len(mutants))
        ) as pool:
            pending = [pool.submit(runner.judge, m) for m in mutants]
            for future in as_completed(pending):
                verdicts.append(future.result())
                say(verdicts[-1].line())
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        if _status(target.root) != before:
            raise Refused(["the working tree changed during the run (git status --porcelain)"])
    order = {m.name: i for i, m in enumerate(mutants)}
    verdicts.sort(key=lambda v: order[v.name])
    return Report(tuple(verdicts), baseline_seconds, time.monotonic() - started)
