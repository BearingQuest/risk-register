"""The mutation harness on a tiny package (`tests/mutation/fixture/`): one mutant for each verdict,
the refusals, and the rules that keep the working tree and the code under test straight."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from _proc import run

from mutation import harness
from mutation.__main__ import main
from mutation.harness import CAUGHT, ERROR, SURVIVED, Refused, Report, Target, Verdict
from mutation.model import Mutant, load_mutants

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture"
SOURCE = "src/tinypkg/__init__.py"
GREEN = (
    "tests/checks_add.py",
    "tests/checks_double.py",
    "tests/checks_spin.py",
    "tests/checks_empty.py",
)
TARGET = Target(FIXTURE, package="tinypkg", suite=GREEN)
RED_TARGET = Target(FIXTURE, package="tinypkg", suite=(*GREEN, "tests/redcheck.py"))
TIMEOUT = 3.0
SLOW = 4.0  # how long tests/checks_slow.py sleeps, past TIMEOUT
SLOW_TARGET = Target(
    FIXTURE, package="tinypkg", suite=("tests/checks_double.py", "tests/checks_slow.py")
)

CAUGHT_ONE = Mutant("caught", SOURCE, "return a + b", "return a - b", ("tests/checks_add.py",))
SURVIVING = Mutant("survives", SOURCE, "return n * 2", "return n + n", ("tests/checks_double.py",))
HANGING = Mutant(
    "hangs",
    SOURCE,
    "def spin() -> int:\n    return 1",
    "def spin() -> int:\n    while True:\n        pass",
    ("tests/checks_spin.py",),
)
NO_TESTS = Mutant("no tests", SOURCE, 'LABEL = "a"', 'LABEL = "b"', ("tests/checks_empty.py",))
MISSING_TEXT = Mutant("missing", SOURCE, "return a * b", "return a", ("tests/checks_add.py",))
TWICE = Mutant("twice", SOURCE, "return", "return 0 +", ("tests/checks_add.py",))


def run_mutants(
    mutants: list[Mutant], tmp_path: Path, target: Target = TARGET, **kwargs: object
) -> tuple[Report, list[str]]:
    said: list[str] = []
    options: dict[str, object] = {"timeout": TIMEOUT, "workers": 4, "scratch_parent": tmp_path}
    report = harness.execute(mutants, target, say=said.append, **{**options, **kwargs})
    return report, said


@pytest.fixture(scope="module")
def five(tmp_path_factory: pytest.TempPathFactory) -> tuple[Report, list[str], Path]:
    scratch = tmp_path_factory.mktemp("scratch")
    report, said = run_mutants([CAUGHT_ONE, SURVIVING, HANGING, NO_TESTS], scratch)
    return report, said, scratch


def verdict(report: Report, name: str) -> Verdict:
    return next(v for v in report.verdicts if v.name == name)


def test_a_mutant_a_test_fails_on_is_caught_and_names_the_first_failing_test(
    five: tuple[Report, list[str], Path],
) -> None:
    found = verdict(five[0], "caught")
    assert found.status == CAUGHT
    assert found.detail == "tests/checks_add.py::test_add"


def test_a_mutant_that_changes_nothing_that_matters_survives_the_whole_suite_too(
    five: tuple[Report, list[str], Path],
) -> None:
    found = verdict(five[0], "survives")
    assert found.status == SURVIVED
    assert "whole suite" in found.detail


def test_a_mutant_that_hangs_is_caught_by_the_timeout(five: tuple[Report, list[str], Path]) -> None:
    found = verdict(five[0], "hangs")
    assert found.status == CAUGHT
    assert found.detail == "timeout after 3s"


def test_a_mutant_with_no_tests_selected_survives(five: tuple[Report, list[str], Path]) -> None:
    found = verdict(five[0], "no tests")
    assert found.status == SURVIVED
    assert found.detail == "no tests selected"


def test_one_line_per_mutant_then_the_totals_and_the_exit_status(
    five: tuple[Report, list[str], Path],
) -> None:
    report, said, _ = five
    assert sorted(said) == sorted(v.line() for v in report.verdicts)
    assert [v.name for v in report.verdicts] == ["caught", "survives", "hangs", "no tests"]
    assert report.summary().splitlines()[0] == "4 mutants: 2 caught, 2 survived, 0 errors"
    assert "baseline" in report.summary().splitlines()[1]
    assert report.exit_status == 1


def test_every_scratch_copy_is_removed(five: tuple[Report, list[str], Path]) -> None:
    assert list(five[2].iterdir()) == []


def test_exit_status_is_0_only_when_every_mutant_was_caught() -> None:
    caught = Verdict("a", CAUGHT, "t")
    assert Report((caught,), 0.0, 0.0).exit_status == 0
    assert Report((caught, Verdict("b", SURVIVED, "x")), 0.0, 0.0).exit_status == 1
    assert Report((caught, Verdict("c", ERROR, "x")), 0.0, 0.0).exit_status == 1


def test_a_text_that_is_not_found_refuses_the_run_before_anything_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[object] = []
    monkeypatch.setattr(harness, "run", lambda *a, **k: started.append(a))
    with pytest.raises(Refused) as refused:
        harness.execute([CAUGHT_ONE, MISSING_TEXT], TARGET, scratch_parent=tmp_path)
    assert refused.value.problems == [f"missing: the text to replace is not found in {SOURCE}"]
    assert started == []
    assert list(tmp_path.iterdir()) == []


def test_a_text_found_twice_refuses_the_run(tmp_path: Path) -> None:
    with pytest.raises(Refused) as refused:
        harness.execute([TWICE], TARGET, scratch_parent=tmp_path)
    assert refused.value.problems == [f"twice: the text to replace is found 3 times in {SOURCE}"]


@pytest.mark.parametrize(
    ("mutant", "problem"),
    [
        (Mutant("m", "../x.py", "a", "b", ("tests/checks_add.py",)), "m: ../x.py is not a file"),
        (
            Mutant("m", "/etc/hosts", "a", "b", ("tests/checks_add.py",)),
            "m: /etc/hosts is not a file",
        ),
        (Mutant("m", SOURCE, "a", "b", ("tests/nope.py",)), "m: tests/nope.py is not a file"),
        (Mutant("m", SOURCE, "a", "b", ()), "m: no covering test files"),
        (Mutant("m", SOURCE, "", "b", ("tests/checks_add.py",)), "m: the text to replace is empty"),
        (
            Mutant("m", SOURCE, "def add", "def add", ("tests/checks_add.py",)),
            "m: the replacement is the same as the text",
        ),
    ],
)
def test_a_mutant_that_cannot_be_applied_is_refused(mutant: Mutant, problem: str) -> None:
    assert any(p.startswith(problem) for p in harness.validate([mutant], TARGET))


def test_a_name_used_twice_is_refused() -> None:
    assert "caught: the name is used twice" in harness.validate([CAUGHT_ONE, CAUGHT_ONE], TARGET)


def test_a_red_baseline_refuses_the_run_and_leaves_nothing_behind(tmp_path: Path) -> None:
    red = Mutant("red", SOURCE, "return a + b", "return a - b", ("tests/redcheck.py",))
    with pytest.raises(Refused) as refused:
        harness.execute([red], TARGET, timeout=TIMEOUT, scratch_parent=tmp_path)
    assert refused.value.problems == [
        "the baseline run of the covering files did not pass: tests/redcheck.py::test_red failed"
    ]
    assert list(tmp_path.iterdir()) == []


def test_a_red_whole_suite_baseline_is_not_taken_for_a_catch(tmp_path: Path) -> None:
    report, _ = run_mutants([SURVIVING], tmp_path, RED_TARGET)
    assert verdict(report, "survives").status == SURVIVED
    assert verdict(report, "survives").detail == "whole-suite baseline red, no re-run"


def test_a_mutant_that_stops_collection_is_an_error_not_a_catch(tmp_path: Path) -> None:
    broken = Mutant("broken", SOURCE, "return a + b", "return (", ("tests/checks_add.py",))
    report, _ = run_mutants([broken], tmp_path)
    assert verdict(report, "broken").status == ERROR
    assert report.exit_status == 1


def test_a_mutant_a_covering_file_misses_is_caught_by_the_whole_suite(tmp_path: Path) -> None:
    missed = Mutant("missed", SOURCE, "return a + b", "return a - b", ("tests/checks_double.py",))
    report, _ = run_mutants([missed], tmp_path)
    assert verdict(report, "missed").status == CAUGHT
    assert verdict(report, "missed").detail == "whole suite: tests/checks_add.py::test_add"


def test_the_package_must_be_imported_from_the_copy(tmp_path: Path) -> None:
    env = harness._environment(FIXTURE, TARGET)
    harness.check_code_under_test(FIXTURE, TARGET, env)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    with pytest.raises(harness.WrongCode):
        harness.check_code_under_test(elsewhere, TARGET, env)


def test_a_child_gets_a_built_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in ("COV_CORE_SOURCE", "PYTEST_CURRENT_TEST", "FORCE_COLOR", "GITHUB_ACTIONS"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("PYTHONPATH", "tests")
    env = harness._environment(tmp_path, TARGET)
    assert env["PYTHONPATH"] == str(tmp_path / "src")
    assert set(env) <= {
        *harness.KEPT_ENVIRONMENT,
        "PYTHONPATH",
        "PYTHONDONTWRITEBYTECODE",
        "NO_COLOR",
        "PY_COLORS",
    }
    assert env["PATH"] == os.environ["PATH"]


def test_the_working_tree_is_the_same_after_a_run(tmp_path: Path) -> None:
    before = run(["git", "status", "--porcelain"], cwd=FIXTURE, capture_output=True, text=True)
    run_mutants([CAUGHT_ONE], tmp_path)
    after = run(["git", "status", "--porcelain"], cwd=FIXTURE, capture_output=True, text=True)
    assert after.stdout == before.stdout


def test_a_change_to_the_working_tree_during_the_run_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = iter(["", " M x\n"])
    monkeypatch.setattr(harness, "_status", lambda root: next(answers))
    with pytest.raises(Refused, match="working tree changed"):
        harness.execute([CAUGHT_ONE], TARGET, timeout=TIMEOUT, scratch_parent=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_mutants_file_is_read_as_a_list_of_mutants(tmp_path: Path) -> None:
    good = tmp_path / "good.py"
    good.write_text(
        "from mutation.model import Mutant\nMUTANTS = [Mutant('a', 'b', 'c', 'd', ('e',))]\n",
        encoding="utf-8",
    )
    assert load_mutants(good) == [Mutant("a", "b", "c", "d", ("e",))]
    for text in ("MUTANTS = []\n", "MUTANTS = ['x']\n", "x = 1\n"):
        bad = tmp_path / "bad.py"
        bad.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="MUTANTS"):
            load_mutants(bad)
    with pytest.raises(ValueError, match="no such file"):
        load_mutants(tmp_path / "absent.py")


def test_a_failing_test_is_named_from_the_copy_even_when_the_scratch_folder_is_a_symlink(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    report, _ = run_mutants([CAUGHT_ONE], tmp_path, scratch_parent=link)
    assert verdict(report, "caught").detail == "tests/checks_add.py::test_add"


MISSED = Mutant("missed", SOURCE, "return a + b", "return a - b", ("tests/checks_double.py",))
HANGS_ELSEWHERE = Mutant(
    "hangs elsewhere", SOURCE, HANGING.old, HANGING.new, ("tests/checks_double.py",)
)


def test_a_whole_suite_longer_than_the_covering_timeout_still_catches_what_only_it_sees(
    tmp_path: Path,
) -> None:
    assert SLOW > TIMEOUT
    assert f"SLOW_SECONDS = {SLOW:g}" in (FIXTURE / "tests/checks_slow.py").read_text("utf-8")
    report, _ = run_mutants([MISSED], tmp_path, SLOW_TARGET, suite_timeout=60.0)
    assert verdict(report, "missed") == Verdict(
        "missed", CAUGHT, "whole suite: tests/checks_slow.py::test_slow_add"
    )


def test_a_whole_suite_that_times_out_in_a_clean_copy_is_an_error_not_a_survivor(
    tmp_path: Path,
) -> None:
    report, _ = run_mutants([MISSED], tmp_path, SLOW_TARGET, suite_timeout=1.0)
    assert verdict(report, "missed") == Verdict(
        "missed", ERROR, "whole-suite baseline timed out after 1s"
    )
    assert report.exit_status == 1


def test_a_whole_suite_re_run_that_times_out_is_an_error_not_a_catch(tmp_path: Path) -> None:
    report, _ = run_mutants([HANGS_ELSEWHERE], tmp_path, suite_timeout=3.0)
    assert verdict(report, "hangs elsewhere") == Verdict(
        "hangs elsewhere", ERROR, "whole suite: timeout after 3s"
    )
    assert report.exit_status == 1


def test_covering_runs_get_the_timeout_and_whole_suite_runs_the_suite_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[tuple[str, ...], float]] = []

    def fake(
        copy: Path, target: Target, args: tuple[str, ...], timeout: float, env: dict[str, str]
    ) -> harness._Outcome:
        calls.append((args, timeout))
        return harness._Outcome(0, "")

    monkeypatch.setattr(harness, "_pytest", fake)
    run_mutants([SURVIVING], tmp_path, timeout=7.0, suite_timeout=77.0)
    assert calls == [
        (("tests/checks_double.py",), 7.0),  # the baseline
        (("tests/checks_double.py",), 7.0),  # the mutant's covering file
        (GREEN, 77.0),  # is the suite green
        (GREEN, 77.0),  # the mutant against the whole suite
    ]


def test_a_child_pytest_never_starts_workers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    commands: list[list[str]] = []

    def fake(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(harness, "run", fake)
    harness._pytest(tmp_path, TARGET, ("tests/checks_add.py",), 1.0, {})
    (command,) = commands
    at = command.index("no:xdist")
    assert command[at - 1] == "-p"
    assert "-n" not in command and "--numprocesses" not in command


def test_the_suite_timeout_must_be_above_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(HERE / "mutants" / "pr17.py"), "--suite-timeout", "0"]) == 2
    assert "must be above 0" in capsys.readouterr().err


def test_the_default_suite_timeout_is_longer_than_the_default_for_covering_files() -> None:
    """The whole suite takes minutes (336 s on a Mac in December 2026) and a few files seconds;
    one 300 s limit for both made every re-run report a red baseline."""
    assert harness.DEFAULT_SUITE_TIMEOUT >= 1800.0
    assert harness.DEFAULT_SUITE_TIMEOUT > harness.DEFAULT_TIMEOUT
