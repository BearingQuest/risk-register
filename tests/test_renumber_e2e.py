"""R10: `brg renumber` through the command line: two branches each create R-0001 (`brg init`,
`brg new`), one is merged, and on the other `brg renumber R-0001` renumbers it, with an issue on
that branch that names it, and `brg lint --require-baseline` is clean after; and the exit codes
and the log."""

import json
from pathlib import Path
from typing import Any

import pytest
from _git import branch_from, git, init_repo
from _init_answers import script as init_script
from _new_setup import StopAt, files, issue_answers, risk_answers
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.commands import init as init_command
from bearing_register.commands import new as new_command
from bearing_register.commands import renumber as renumber_command
from bearing_register.prompts import ScriptedPrompter

runner = CliRunner()
FIRST = "risks/R-0001-attacker-signs-in-with-a-stolen-password.yaml"
SECOND_TITLE = "Vendor outage stops billing"
ISSUE = "issues/I-0001-backups-failed-for-three-nights.yaml"


def patch(monkeypatch: pytest.MonkeyPatch, module: Any, given: list[str]) -> ScriptedPrompter:
    prompter = ScriptedPrompter(given)
    monkeypatch.setattr(module, "StdinPrompter", lambda: prompter)
    return prompter


def new_record(repo: Path, monkeypatch: pytest.MonkeyPatch, given: list[str]) -> None:
    patch(monkeypatch, new_command, given)
    result = runner.invoke(app, ["new", "--root", str(repo)])
    assert result.exit_code == 0, result.output


def lint(repo: Path) -> Any:
    return runner.invoke(app, ["lint", "--root", str(repo), "--require-baseline"])


def commit_all(repo: Path) -> None:
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "-m", "work")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two branches from one register commit each add R-0001; the first is merged into `main`;
    HEAD is on the second, which also has an issue that names its R-0001."""
    folder = init_repo(tmp_path / "e2e")
    patch(monkeypatch, init_command, init_script())
    assert runner.invoke(app, ["init", "--root", str(folder)]).exit_code == 0
    commit_all(folder)
    start = git(folder, "rev-parse", "HEAD")
    branch_from(folder, "feat/vendor", start)
    new_record(folder, monkeypatch, risk_answers(SECOND_TITLE))
    commit_all(folder)
    branch_from(folder, "feat/password", start)
    new_record(folder, monkeypatch, risk_answers())
    new_record(folder, monkeypatch, issue_answers())
    commit_all(folder)
    git(folder, "checkout", "--quiet", "main")
    git(folder, "merge", "--quiet", "--ff-only", "feat/vendor")
    git(folder, "checkout", "--quiet", "feat/password")
    return folder


def test_two_branches_take_r_0001_and_the_second_is_renumbered_and_lints_clean(
    repo: Path,
) -> None:
    before = lint(repo)
    assert before.exit_code == 1
    assert "BRG-E106" in before.output
    assert "brg renumber" in before.output

    result = runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    assert result.exit_code == 0, result.output
    assert "Renumbered R-0001 to R-0002" in result.output
    assert f"{FIRST} -> {FIRST.replace('R-0001', 'R-0002')}" in result.output
    assert f"updated {ISSUE}: risks[]" in result.output

    after = lint(repo)
    assert after.exit_code == 0, after.output
    assert "0 errors, 0 warnings in 2 records checked" in after.output
    assert "R-0002" in (repo / ISSUE).read_text(encoding="utf-8")
    assert "R-0001" not in (repo / ISSUE).read_text(encoding="utf-8")
    assert not (repo / FIRST).exists()


def test_renumber_changes_files_and_nothing_else(repo: Path) -> None:
    head = git(repo, "rev-parse", "HEAD")
    branch = git(repo, "branch", "--show-current")
    assert runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)]).exit_code == 0
    assert git(repo, "rev-parse", "HEAD") == head
    assert git(repo, "branch", "--show-current") == branch
    assert git(repo, "diff", "--cached", "--name-only") == ""


def test_a_second_renumber_is_refused_because_the_clash_is_gone(repo: Path) -> None:
    runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    again = runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    assert again.exit_code == 2
    assert "no record with that ID" in again.stderr


def test_on_the_default_branch_the_command_line_refuses_with_exit_2(repo: Path) -> None:
    git(repo, "checkout", "--quiet", "main")
    before = files(repo)
    result = runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    assert result.exit_code == 2
    assert "brg renumber: you are on the default branch; create a branch first" in result.stderr
    assert files(repo) == before


def test_a_bad_id_on_the_command_line_is_exit_2(repo: Path) -> None:
    result = runner.invoke(app, ["renumber", "../R-0001", "--root", str(repo)])
    assert result.exit_code == 2
    assert result.stderr.startswith("brg renumber: a record ID looks like R-0042")


def test_a_merged_id_is_refused_with_exit_2(repo: Path) -> None:
    git(repo, "checkout", "--quiet", "-b", "feat/later", "main")
    before = files(repo)
    result = runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    assert result.exit_code == 2
    assert "already on the default branch" in result.stderr
    assert files(repo) == before


def test_stopping_with_ctrl_c_at_the_choice_is_exit_130_and_nothing_changed(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "risks/R-0001-second-copy.yaml").write_text(
        (repo / FIRST).read_text(encoding="utf-8"), encoding="utf-8"
    )
    before = files(repo)
    stopper = StopAt(["1"], 0)
    monkeypatch.setattr(renumber_command, "StdinPrompter", lambda: stopper)
    result = runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    assert result.exit_code == 130
    assert "brg renumber: cancelled; nothing was written" in result.stderr
    assert files(repo) == before


def test_without_a_terminal_a_question_is_refused_and_nothing_is_written(repo: Path) -> None:
    (repo / "risks/R-0001-second-copy.yaml").write_text(
        (repo / FIRST).read_text(encoding="utf-8"), encoding="utf-8"
    )
    before = files(repo)
    result = runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    assert result.exit_code == 2
    assert files(repo) == before


def test_the_log_carries_only_counts_beside_the_command_and_exit_code(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")
    result = runner.invoke(app, ["renumber", "R-0001", "--root", str(repo)])
    events = [json.loads(line) for line in result.stderr.splitlines() if line.startswith("{")]
    (event,) = [e for e in events if e["event"] == "renumber_finished"]
    assert (event["command"], event["exit_code"], event["warnings"]) == ("renumber", 0, 0)
    assert set(event) == {
        "command", "exit_code", "warnings",
        "event", "level", "logger", "request_id", "time",
    }  # fmt: skip


def test_renumber_is_in_the_command_line_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert "renumber" in result.output
    assert "next free ID" in runner.invoke(app, ["renumber", "--help"]).output
