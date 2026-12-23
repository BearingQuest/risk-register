"""`brg edit` through the command line: `brg init`, `brg new`, then edit through each risk gate,
with `brg lint --require-baseline` clean at every step; and the exit codes and the log."""

import json
from pathlib import Path
from typing import Any

import pytest
from _edit_setup import ACCEPT, BASELINE, NEXT, RATIONALE, land
from _git import branch_from, git, init_repo
from _init_answers import script as init_script
from _new_setup import StopAt, files, risk_answers
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.commands import edit as edit_command
from bearing_register.commands import init as init_command
from bearing_register.commands import new as new_command
from bearing_register.prompts import ScriptedPrompter

runner = CliRunner()
RISK = "risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml"
# One role (the init script picks security), so every owner is answer 1.
MITIGATE = [
    NEXT,
    BASELINE,
    "3",
    RATIONALE,
    "2",
    "2",
    "Roll out a password manager",
    "1",
    "Pick the product",
    "2027-03-31",
    "y",
    "Roll it out to everyone",
    "2027-06-30",
    "n",
    "y",
    "Turn on a second factor for admins",
    "1",
    "Enable it",
    "2027-09-30",
    "n",
    "n",
]


def patch(monkeypatch: pytest.MonkeyPatch, module: Any, given: list[str]) -> ScriptedPrompter:
    prompter = ScriptedPrompter(given)
    monkeypatch.setattr(module, "StdinPrompter", lambda: prompter)
    return prompter


def lint_clean(repo: Path, records: int) -> None:
    result = runner.invoke(app, ["lint", "--root", str(repo), "--require-baseline"])
    assert result.exit_code == 0, result.output
    assert f"0 errors, 0 warnings in {records} record" in result.output


def edit_through_the_cli(
    repo: Path, monkeypatch: pytest.MonkeyPatch, given: list[str], record_id: str = "R-0001"
) -> str:
    patch(monkeypatch, edit_command, given)
    result = runner.invoke(app, ["edit", record_id, "--root", str(repo)])
    assert result.exit_code == 0, result.output
    return result.output


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`brg init`, `brg new` and the risk on the default branch; HEAD on a new branch."""
    folder = init_repo(tmp_path / "e2e")
    patch(monkeypatch, init_command, init_script())
    assert runner.invoke(app, ["init", "--root", str(folder)]).exit_code == 0
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "-m", "register")
    branch_from(folder, "feat/first-risk", git(folder, "rev-parse", "HEAD"))
    patch(monkeypatch, new_command, risk_answers(likelihood="3", impact="4"))
    assert runner.invoke(app, ["new", "--root", str(folder)]).exit_code == 0
    lint_clean(folder, 1)
    land(folder)
    return folder


def test_init_new_then_edit_through_each_gate_with_lint_clean_at_each_step(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = edit_through_the_cli(repo, monkeypatch, [NEXT, "3"])  # assessing
    assert "status identified to assessing · added category" in out
    lint_clean(repo, 1)
    land(repo)

    out = edit_through_the_cli(repo, monkeypatch, [NEXT, BASELINE, ACCEPT, RATIONALE])  # active
    assert "status assessing to active" in out
    assert "current_control_baseline, response.kind, response.rationale" in out
    lint_clean(repo, 1)
    land(repo)

    out = edit_through_the_cli(repo, monkeypatch, ["2"])  # closed
    assert "status active to closed · added no fields" in out
    lint_clean(repo, 1)


def test_a_mitigate_response_through_the_command_line_lints_clean(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit_through_the_cli(repo, monkeypatch, [NEXT, "3"])
    land(repo)
    out = edit_through_the_cli(repo, monkeypatch, MITIGATE)
    assert "assessment.target_residual.likelihood" in out
    assert "treatment.actions" in out
    lint_clean(repo, 1)
    text = (repo / RISK).read_text(encoding="utf-8")
    assert text.count("due_on:") == 3
    assert "computed" not in text


def test_edit_changes_files_and_nothing_else(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    head = git(repo, "rev-parse", "HEAD")
    branch = git(repo, "branch", "--show-current")
    edit_through_the_cli(repo, monkeypatch, [NEXT, "3"])
    assert git(repo, "rev-parse", "HEAD") == head
    assert git(repo, "branch", "--show-current") == branch
    assert git(repo, "diff", "--cached", "--name-only") == ""
    assert git(repo, "status", "--porcelain") == f"M {RISK}"  # `git` trims the leading space


def test_on_the_default_branch_the_command_line_refuses_with_exit_2(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(repo, "checkout", "--quiet", "main")
    prompter = patch(monkeypatch, edit_command, [NEXT, "3"])
    before = files(repo)
    result = runner.invoke(app, ["edit", "R-0001", "--root", str(repo)])
    assert result.exit_code == 2
    assert "brg edit: you are on the default branch; create a branch first" in result.stderr
    assert prompter.prompts == []
    assert files(repo) == before


def test_a_bad_id_on_the_command_line_is_exit_2(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch(monkeypatch, edit_command, [])
    result = runner.invoke(app, ["edit", "../R-0001", "--root", str(repo)])
    assert result.exit_code == 2
    assert result.stderr.startswith("brg edit: a record ID looks like R-0042")


def test_stopping_with_ctrl_c_is_exit_130_and_the_file_is_as_it_was(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = files(repo)
    stopper = StopAt([NEXT, "3"], 1)  # at the category question
    monkeypatch.setattr(edit_command, "StdinPrompter", lambda: stopper)
    result = runner.invoke(app, ["edit", "R-0001", "--root", str(repo)])
    assert result.exit_code == 130
    assert "brg edit: cancelled; nothing was written" in result.stderr
    assert files(repo) == before


def test_without_a_terminal_the_command_line_refuses_before_any_question(repo: Path) -> None:
    before = files(repo)
    result = runner.invoke(app, ["edit", "R-0001", "--root", str(repo)])
    assert result.exit_code == 2
    assert files(repo) == before


def test_the_log_carries_only_counts_beside_the_command_and_exit_code(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")
    patch(monkeypatch, edit_command, [NEXT, "3"])
    result = runner.invoke(app, ["edit", "R-0001", "--root", str(repo)])
    events = [json.loads(line) for line in result.stderr.splitlines() if line.startswith("{")]
    (event,) = [e for e in events if e["event"] == "edit_finished"]
    assert (event["command"], event["exit_code"], event["warnings"]) == ("edit", 0, 0)
    assert set(event) == {
        "command", "exit_code", "warnings",
        "event", "level", "logger", "request_id", "time",
    }  # fmt: skip


def test_edit_is_in_the_command_line_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert "edit" in result.output
    assert "next status needs" in runner.invoke(app, ["edit", "--help"]).output
