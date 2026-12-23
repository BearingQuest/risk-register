"""`brg new`, "Not sure" (R20) and the whole command end to end: three yes/no questions in order,
stopping at the first yes and going on in that path; three no answers write nothing and exit 0; and
`brg init`, then each kind of record, then `brg lint --require-baseline`."""

from pathlib import Path

import pytest
from _git import branch_from, git, init_repo
from _init_answers import script as init_script
from _new_setup import (
    FINDING_FILE,
    ISSUE_FILE,
    MENU_NOT_SURE,
    RISK_FILE,
    TODAY,
    StopAt,
    files,
    finding_answers,
    go,
    issue_answers,
    make_root,
    risk_answers,
    written,
)
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.commands import init as init_command
from bearing_register.commands import new as new_command
from bearing_register.commands.new import run
from bearing_register.core import triage
from bearing_register.errors import PromptCancelledError, TooManyAttemptsError
from bearing_register.prompts import ScriptedPrompter

runner = CliRunner()
Q1, Q2, Q3 = (
    "Did an audit, test, scan or review find this? (y/n)",
    "Has it already happened? (y/n)",
    "Could it happen in the next year? (y/n)",
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_root(tmp_path)


def after_menu(answers: list[str]) -> list[str]:
    """The answers of a path without its menu pick: Not sure's own menu pick is 4."""
    return answers[1:]


def test_all_three_no_says_no_entry_is_needed_writes_nothing_and_exits_0(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = files(root)
    prompter = ScriptedPrompter([MENU_NOT_SURE, "n", "no", "N"])
    assert run(root, TODAY, None, prompter) == 0
    assert prompter.prompts == ["Enter a number", Q1, Q2, Q3]
    assert capsys.readouterr().out.splitlines()[-1] == "No entry is needed. Nothing was written."
    assert files(root) == before


def test_a_yes_at_the_first_question_goes_on_as_a_finding_and_asks_nothing_more_of_the_three(
    root: Path,
) -> None:
    given = [MENU_NOT_SURE, "y", *after_menu(finding_answers(link=["Nothing covers it."]))]
    prompter = ScriptedPrompter(given)
    assert run(root, TODAY, None, prompter) == 0
    assert prompter.prompts[1:3] == [Q1, "1/5 Title: what was found, in a few words"]
    assert Q2 not in prompter.prompts
    assert Q3 not in prompter.prompts
    assert list(written(root, "findings")) == [FINDING_FILE]
    assert written(root, "issues") == {}
    assert written(root, "risks") == {}


def test_no_then_yes_goes_on_as_an_issue(root: Path) -> None:
    given = [MENU_NOT_SURE, "n", "y", *after_menu(issue_answers(link=["Nothing covers it."]))]
    prompter = ScriptedPrompter(given)
    assert run(root, TODAY, None, prompter) == 0
    assert prompter.prompts[1:4] == [Q1, Q2, "1/4 Title: what went wrong, in a few words"]
    assert Q3 not in prompter.prompts
    assert list(written(root, "issues")) == [ISSUE_FILE]
    assert written(root, "findings") == {}


def test_no_no_yes_goes_on_as_a_risk(root: Path) -> None:
    given = [MENU_NOT_SURE, "n", "n", "y", *after_menu(risk_answers())]
    prompter = ScriptedPrompter(given)
    assert run(root, TODAY, None, prompter) == 0
    assert prompter.prompts[1:5] == [
        Q1,
        Q2,
        Q3,
        "1/5 Title: what could go wrong, in a few words",
    ]
    assert list(written(root, "risks")) == [RISK_FILE]


def test_a_risk_from_not_sure_still_gets_the_gap_offer(root: Path) -> None:
    given = [MENU_NOT_SURE, "n", "n", "y", "Lack of MFA", "2", *finding_answers()[2:-1], "Nothing."]
    assert go(root, given) == 0
    assert "findings/F-0001-lack-of-mfa.yaml" in files(root)
    assert written(root, "risks") == {}


def test_a_yes_or_no_has_no_default_and_a_third_empty_answer_writes_nothing(root: Path) -> None:
    before = files(root)
    with pytest.raises(TooManyAttemptsError):
        go(root, [MENU_NOT_SURE, "", "", ""])
    assert files(root) == before


def test_anything_but_y_or_n_is_asked_again(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    go(root, [MENU_NOT_SURE, "maybe", "n", "n", "n"])
    assert "Type y or n." in capsys.readouterr().err


def test_stopping_part_way_through_not_sure_writes_nothing(root: Path) -> None:
    before = files(root)
    full = [MENU_NOT_SURE, "n", "n", "y", *risk_answers()[1:]]
    for stop in range(len(full)):
        with pytest.raises(PromptCancelledError):
            run(root, TODAY, None, StopAt(full, stop))
        assert files(root) == before, stop
    assert go(root, full) == 0


def test_the_menu_wording_for_not_sure_is_unchanged() -> None:
    assert triage.NOT_SURE_QUESTIONS == (
        ("Did an audit, test, scan or review find this?", triage.FINDING),
        ("Has it already happened?", triage.ISSUE),
        ("Could it happen in the next year?", triage.RISK),
    )


# -- the command line ----------------------------------------------------------------------------


def patch_terminal(monkeypatch: pytest.MonkeyPatch, given: list[str]) -> ScriptedPrompter:
    prompter = ScriptedPrompter(given)
    monkeypatch.setattr(new_command, "StdinPrompter", lambda: prompter)
    return prompter


def test_the_command_line_exits_0_when_all_three_are_no(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_terminal(monkeypatch, [MENU_NOT_SURE, "n", "n", "n"])
    result = runner.invoke(app, ["new", "--root", str(root)])
    assert result.exit_code == 0
    assert "No entry is needed. Nothing was written." in result.output
    assert not (root / "risks").exists()
    assert not (root / "issues").exists()
    assert not (root / "findings").exists()


def test_the_command_line_exits_130_when_the_person_stops_in_the_chain(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = issue_answers()[: 7 + 1]
    patch_terminal(monkeypatch, given)
    result = runner.invoke(app, ["new", "--root", str(root)])
    assert result.exit_code == 130
    assert "cancelled; nothing was written" in result.output
    assert written(root, "issues") == {}


def test_the_command_line_writes_an_issue_and_exits_0(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_terminal(monkeypatch, issue_answers(link=["A reason."]))
    result = runner.invoke(app, ["new", "--root", str(root)])
    assert result.exit_code == 0, result.output
    assert f"Created issues/{ISSUE_FILE}" in result.output


# -- init, a risk, an issue linked to it, a finding with no risk, then lint -----------------------


def test_init_then_each_kind_of_record_then_lint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = init_repo(tmp_path / "e2e")
    monkeypatch.setattr(init_command, "StdinPrompter", lambda: ScriptedPrompter(init_script()))
    assert runner.invoke(app, ["init", "--root", str(repo)]).exit_code == 0
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "-m", "register")
    start = git(repo, "rev-parse", "HEAD")
    branch_from(repo, "feat/first-records", start)

    for given in (
        risk_answers(),
        issue_answers(link=["1"]),
        finding_answers(link=["3", "No risk record covers it yet."]),
    ):
        # the init register has one role, so the owner pick is still "1"
        patch_terminal(monkeypatch, given)
        made = runner.invoke(app, ["new", "--root", str(repo)])
        assert made.exit_code == 0, made.output

    assert sorted(written(repo, "risks")) == [RISK_FILE]
    assert sorted(written(repo, "issues")) == [ISSUE_FILE]
    assert sorted(written(repo, "findings")) == [FINDING_FILE]
    result = runner.invoke(app, ["lint", "--root", str(repo), "--require-baseline"])
    assert result.exit_code == 0, result.output
    assert "0 errors, 0 warnings in 3 records checked" in result.output
    # brg wrote files and nothing else: no commit, no staged change, still the same branch.
    assert git(repo, "rev-parse", "HEAD") == start
    assert git(repo, "diff", "--cached", "--name-only") == ""
    assert git(repo, "branch", "--show-current") == "feat/first-records"
    assert git(repo, "status", "--porcelain").splitlines() == [
        "?? findings/",
        "?? issues/",
        "?? risks/",
    ]
