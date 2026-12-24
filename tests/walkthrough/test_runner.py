"""Checks on the walkthrough runner itself: it must fail when it should, and never hang.

Every case runs twice, on plain pipes (anywhere, so the Claude sandbox runs them) and in a real
pseudo-terminal (skipped where none can be opened). The program under test is a few lines of Python
standing in for brg. The cases the walkthrough depends on: a wrong expected line FAILS; a step that
never appears times out and FAILS instead of hanging; a crash FAILS and the transcript is kept; a
secret answer never reaches the transcript and an answer that is printed back is caught.
"""

import shutil
import sys
import time
from pathlib import Path

import pytest
from _canary import TOKEN

from walkthrough.playback import FAIL, NOT_RUN, PASS, Workspace, child_env
from walkthrough.ptydriver import CTRL_C, Child, can_open_pty
from walkthrough.scenarios import (
    EMPTY,
    SCENARIOS,
    Command,
    Run,
    Scenario,
    Step,
    cancel,
    see,
    text,
)

# The pty cases fork a child (`pty.fork`), which is unsafe in a multi-threaded process such as an
# xdist worker, so the whole file runs in the serial `-m walkthrough` part of `make check`.
pytestmark = pytest.mark.walkthrough

_WHY = can_open_pty()
SPAWNS = [
    pytest.param(Child.on_pipes, id="pipes"),
    pytest.param(
        Child.in_pty,
        id="pty",
        marks=pytest.mark.skipif(_WHY is not None, reason=f"{_WHY}; runs in CI and on a Mac"),
    ),
]

GREET = "name = input('Name: '); print('Hello,', name)"  # prints the answer back
QUIET = "input('Name: '); print('Hello')"  # does not
SECRET = f"{TOKEN}-hunter2"


@pytest.fixture(params=SPAWNS)
def make(request: pytest.FixtureRequest, tmp_path: Path):
    """A workspace that runs `python -c SCRIPT` as the program, on pipes or in a pseudo-terminal."""

    def build() -> Workspace:
        return Workspace(
            tmp_path / "w",
            brg=Path(sys.executable),
            spawn=request.param,
            transcript_path=tmp_path / "transcript.txt",
        )

    return build


def program(script: str, *steps: Step, exit_code: int = 0, **checks) -> Scenario:
    return Scenario("fake", EMPTY, (Run(("-c", script), steps, exit_code),), **checks)


def test_a_matching_scenario_passes_and_marks_the_answer(make) -> None:
    workspace = make()
    scenario = program(GREET, text("Name", "Ada"), see("Hello, Ada"))
    assert workspace.run(scenario).status == PASS
    assert "[sent: Ada]" in workspace.transcript.text()
    assert "Hello, Ada" in workspace.transcript.text()


def test_a_wrong_expected_line_fails_and_shows_what_was_shown(make) -> None:
    outcome = make().run(program(GREET, text("Name", "Ada"), see("Hello, Grace")))
    assert outcome.status == FAIL
    assert "'Hello, Grace'" in outcome.detail  # what was expected
    assert "Hello, Ada" in outcome.detail  # what the screen showed


def test_a_wrong_exit_code_fails(make) -> None:
    outcome = make().run(program(GREET, text("Name", "Ada"), see("Hello, Ada"), exit_code=2))
    assert outcome.status == FAIL
    assert "exit code 0, expected 2" in outcome.detail


def test_a_step_that_never_appears_times_out_and_does_not_hang(make) -> None:
    script = "import time; print('ready'); time.sleep(60)"
    scenario = program(script, Step(("ready",)), Step(("never shown",), timeout=0.5))
    started = time.monotonic()
    outcome = make().run(scenario)
    assert outcome.status == FAIL
    assert "timed out after 0.5s waiting for 'never shown'" in outcome.detail
    assert "ready" in outcome.detail
    assert time.monotonic() - started < 20  # the sleeping program was killed, not waited for


def test_a_crash_fails_and_the_transcript_is_kept(make, tmp_path: Path) -> None:
    script = "print('starting'); raise RuntimeError('crashed on purpose')"
    outcome = make().run(program(script, see("starting")))
    assert outcome.status == FAIL
    assert "exit code 1, expected 0" in outcome.detail
    kept = (tmp_path / "transcript.txt").read_text(encoding="utf-8")
    assert "starting" in kept
    assert "crashed on purpose" in kept
    assert "!!! FAIL" in kept


def test_a_program_that_ends_early_fails_without_waiting_for_the_timeout(make) -> None:
    started = time.monotonic()
    outcome = make().run(program("print('hi')", Step(("never shown",), timeout=30)))
    assert outcome.status == FAIL
    assert "ended before showing 'never shown'" in outcome.detail
    assert time.monotonic() - started < 15


def test_ctrl_c_reaches_the_program(make) -> None:
    script = (
        "import sys\n"
        "try:\n"
        "    input('Go: ')\n"
        "except KeyboardInterrupt:\n"
        "    print('stopped')\n"
        "    sys.exit(130)\n"
    )
    scenario = program(script, cancel("Go: "), see("stopped"), exit_code=130)
    outcome = make().run(scenario)
    assert outcome.status == PASS, outcome.detail


def test_crlf_and_split_output_match_as_plain_lines(make) -> None:
    script = "import sys; sys.stdout.write('one\\r\\ntwo\\r\\n'); sys.stdout.flush()"
    assert make().run(program(script, see("one\ntwo\n"))).status == PASS


def test_a_secret_answer_is_marked_by_length_and_never_recorded(make) -> None:
    workspace = make()
    scenario = program(
        QUIET,
        Step(("Name: ",), SECRET, secret=True),
        see("Hello"),
        canaries=(SECRET,),
    )
    assert workspace.run(scenario).status == PASS
    shown = workspace.transcript.text()
    assert f"[sent: a secret answer, {len(SECRET)} characters]" in shown
    assert SECRET not in shown
    assert TOKEN not in shown


def test_an_answer_the_program_prints_back_is_caught(make) -> None:
    scenario = program(
        GREET,
        Step(("Name: ",), SECRET, secret=True),
        see("Hello,"),
        canaries=(SECRET,),
    )
    outcome = make().run(scenario)
    assert outcome.status == FAIL
    assert "appeared in what brg printed" in outcome.detail
    assert SECRET not in outcome.detail


def test_a_file_the_program_must_not_write_is_caught(make, tmp_path: Path) -> None:
    script = "open('stray.txt', 'w').write('x'); print('done')"
    scenario = program(script, see("done"), unchanged=True)
    outcome = make().run(scenario)
    assert outcome.status == FAIL
    assert "nothing should have been" in outcome.detail


def test_a_command_after_the_scenario_is_checked_by_its_last_line(make) -> None:
    ok = Command(("-c", "print('1 line'); print('last')"), 0, "last")
    wrong = Command(("-c", "print('last')"), 0, "first")
    passing = program("print('hi')", see("hi"), after=(ok,))
    failing = program("print('hi')", see("hi"), after=(wrong,))
    assert make().run(passing).status == PASS
    assert make().run(failing).status == FAIL


def test_the_register_setup_failing_is_one_failure_and_the_rest_not_run(tmp_path: Path) -> None:
    false = shutil.which("false")
    assert false is not None
    workspace = Workspace(tmp_path / "w", brg=Path(false), spawn=Child.on_pipes)
    outcomes = [workspace.run(scenario) for scenario in SCENARIOS if scenario.needs_template]
    assert {outcome.status for outcome in outcomes} == {NOT_RUN}
    setup = workspace.run(SCENARIOS[0])
    assert setup.status == FAIL
    assert workspace.setup_outcome is setup  # played once; every later call returns it
    assert "setup failed" in outcomes[0].detail


def test_the_program_gets_a_built_environment_and_a_home_inside_the_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("GIT_DIR", "/elsewhere")
    env = child_env(tmp_path / "home")
    assert env["HOME"] == str(tmp_path / "home")
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert "BRG_LOG_LEVEL" not in env
    assert "GIT_DIR" not in env


@pytest.mark.skipif(_WHY is not None, reason=f"{_WHY}; runs in CI and on a Mac")
def test_the_program_sees_a_terminal_in_a_pseudo_terminal(tmp_path: Path) -> None:
    script = (
        "import sys; print('tty', sys.stdin.isatty(), sys.stdout.isatty(), sys.stderr.isatty())"
    )
    workspace = Workspace(tmp_path / "w", brg=Path(sys.executable), spawn=Child.in_pty)
    assert workspace.run(program(script, see("tty True True True"))).status == PASS


def test_ctrl_c_is_the_one_key_the_runner_sends_as_an_interrupt() -> None:
    assert CTRL_C.data == "\x03"
