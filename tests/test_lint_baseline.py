"""E105, E106, E310, W301 and E301 end to end, and `brg lint`'s two new options.

R9: E105 (the same ID in two records) and E106 (a branch adds an ID the default branch's tip took).
R11: E310 (a record on the default branch has no file here); a record created and removed on the
same branch, and a slug rename, pass."""

import json
import re
from collections.abc import Mapping
from pathlib import Path

import pytest
from _git import clear, git, init_repo, repo_with_history
from _golden import write_linted_register, write_register
from _records import CANARY
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.examples import RISK, RISK_PATH, RISK_TWO, RISK_TWO_PATH
from bearing_register.lint.report import render
from bearing_register.lint.runner import exit_status, lint

runner = CliRunner()
MAIN = "mode: live\ndefault_branch: main\n"
BEARING = {"bearing.yaml": MAIN}
RISK_THREE_PATH = "risks/R-0003-weak-backups.yaml"
RISK_THREE = RISK.replace("R-0001", "R-0003").replace(
    "Attacker signs in with a stolen password", "Backups cannot be restored after an attack"
)
OPTIONS = BaselineOptions()


@pytest.fixture(autouse=True)
def debug_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "80")


def branch(
    tmp_path: Path,
    main: tuple[Mapping[str, str], ...],
    working: Mapping[str, str],
    after: int | None = 0,
) -> Path:
    """The trunk's commits, HEAD on a branch cut after commit `after`, and `working` on disk."""
    root = repo_with_history(tmp_path / "repo", main, after)
    clear(root)
    return write_register(root, {**BEARING, **working})


def codes(root: Path, options: BaselineOptions | None = OPTIONS) -> list[tuple[str, str | None]]:
    return [(finding.code, finding.path) for finding in lint(root, options).findings]


# -- E105 ---------------------------------------------------------------------------------------


def test_two_files_with_one_id_each_get_an_e105(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK, "risks/R-0001-other.yaml": RISK})
    assert codes(tmp_path, None) == [
        ("BRG-E105", "risks/R-0001-other.yaml"),
        ("BRG-E105", RISK_PATH),
    ]


def test_three_files_with_one_id_give_three_findings_and_other_ids_none(tmp_path: Path) -> None:
    write_register(
        tmp_path,
        {
            RISK_PATH: RISK,
            "risks/R-0001-b.yaml": RISK,
            "risks/R-0001-c.yaml": RISK,
            RISK_TWO_PATH: RISK_TWO,
        },
    )
    assert [path for _, path in codes(tmp_path, None)] == [
        "risks/R-0001-b.yaml",
        "risks/R-0001-c.yaml",
        RISK_PATH,
    ]


def test_e105_needs_no_git_and_gives_no_w301_without_a_comparison(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK, "risks/R-0001-other.yaml": RISK})
    assert {code for code, _ in codes(tmp_path, None)} == {"BRG-E105"}


def test_e105_counts_a_file_that_failed_to_load(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK, "risks/R-0001-broken.yaml": "id: [\n"})
    assert ("BRG-E105", "risks/R-0001-broken.yaml") in codes(tmp_path, None)


# -- E106 ---------------------------------------------------------------------------------------

BASE = {RISK_PATH: RISK}
MOVED_ON = {RISK_PATH: RISK, RISK_TWO_PATH: RISK_TWO}


def test_an_id_this_branch_adds_that_main_took_meanwhile_is_an_e106(tmp_path: Path) -> None:
    root = branch(tmp_path, (BASE, MOVED_ON), {RISK_PATH: RISK, "risks/R-0002-mine.yaml": RISK_TWO})
    assert codes(root) == [("BRG-E106", "risks/R-0002-mine.yaml")]


def test_an_id_main_has_had_since_the_branch_point_is_the_same_record_not_a_collision(
    tmp_path: Path,
) -> None:
    root = branch(tmp_path, (MOVED_ON, MOVED_ON), MOVED_ON)
    assert codes(root) == []


def test_a_new_id_main_does_not_have_passes(tmp_path: Path) -> None:
    root = branch(tmp_path, (BASE, MOVED_ON), {RISK_PATH: RISK, RISK_THREE_PATH: RISK_THREE})
    assert codes(root) == []


def test_e106_places_the_finding_on_the_branchs_file(tmp_path: Path) -> None:
    root = branch(tmp_path, (BASE, MOVED_ON), {RISK_PATH: RISK, "risks/R-0002-mine.yaml": RISK_TWO})
    [finding] = lint(root, OPTIONS).findings
    assert finding.path == "risks/R-0002-mine.yaml"
    assert finding.line is None


# -- E310 ---------------------------------------------------------------------------------------


def test_a_record_on_the_default_branch_with_no_file_here_is_an_e310(tmp_path: Path) -> None:
    root = branch(tmp_path, (MOVED_ON,), BASE)
    assert codes(root) == [("BRG-E310", RISK_TWO_PATH)]


def test_a_slug_rename_passes(tmp_path: Path) -> None:
    root = branch(tmp_path, (MOVED_ON,), {RISK_PATH: RISK, "risks/R-0002-renamed.yaml": RISK_TWO})
    assert codes(root) == []


def test_a_record_created_and_removed_on_this_branch_passes(tmp_path: Path) -> None:
    root = branch(tmp_path, (BASE,), BASE)
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "add")  # the branch commits a new record ...
    write_register(root, {RISK_THREE_PATH: RISK_THREE})
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "-m", "more")
    (root / RISK_THREE_PATH).unlink()  # ... and removes it again
    assert codes(root) == []


def test_a_record_removed_since_the_branch_point_on_main_is_not_this_branchs_to_restore(
    tmp_path: Path,
) -> None:
    root = branch(tmp_path, (MOVED_ON, BASE), MOVED_ON)
    assert codes(root) == []


def test_a_record_whose_file_fails_to_load_still_counts_as_present(tmp_path: Path) -> None:
    root = branch(tmp_path, (MOVED_ON,), {RISK_PATH: RISK, RISK_TWO_PATH: "id: [\n"})
    assert "BRG-E310" not in {code for code, _ in codes(root)}


def test_a_removed_record_is_found_on_the_default_branch_itself(tmp_path: Path) -> None:
    root = branch(tmp_path, (MOVED_ON,), BASE, after=None)
    assert codes(root) == [("BRG-E310", RISK_TWO_PATH)]


def test_every_removed_record_gets_its_own_finding_in_one_order(tmp_path: Path) -> None:
    root = branch(tmp_path, (MOVED_ON,), {})
    assert codes(root) == [("BRG-E310", RISK_PATH), ("BRG-E310", RISK_TWO_PATH)]


def test_e310_changes_the_exit_status_and_w301_does_not(tmp_path: Path) -> None:
    removed = branch(tmp_path / "a", (MOVED_ON,), BASE)
    assert exit_status(lint(removed, OPTIONS)) == 1
    plain = write_register(tmp_path / "b", {RISK_PATH: RISK})
    assert exit_status(lint(plain, OPTIONS)) == 0


# -- W301 and E301 ------------------------------------------------------------------------------


def test_a_folder_that_is_not_a_repository_gets_w301_naming_the_skipped_checks(
    tmp_path: Path,
) -> None:
    write_register(tmp_path, {RISK_PATH: RISK})
    result = lint(tmp_path, OPTIONS)
    assert [(f.code, f.path) for f in result.findings] == [("BRG-W301", None)]
    text = render(result)
    assert text.startswith("warning BRG-W301 this branch: ")
    assert "BRG-E106" in text
    assert "BRG-E310" in text
    assert text.splitlines()[-1] == "0 errors, 1 warning in 1 record checked"


def test_the_same_problem_is_e301_under_require_baseline(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK})
    result = lint(tmp_path, BaselineOptions(require=True))
    assert [(f.code, f.path) for f in result.findings] == [("BRG-E301", None)]
    assert exit_status(result) == 1


def test_a_repository_with_no_commits_passes_even_when_a_comparison_is_required(
    tmp_path: Path,
) -> None:
    root = init_repo(tmp_path / "fresh")
    write_register(root, {RISK_PATH: RISK})
    result = lint(root, BaselineOptions(require=True))
    assert result.findings == ()


def test_a_readable_default_branch_gives_no_w301_or_e301(tmp_path: Path) -> None:
    root = branch(tmp_path, (BASE,), BASE)
    assert lint(root, BaselineOptions(require=True)).findings == ()


def test_a_branch_the_remote_lacks_is_skipped_not_an_error_in_lint(tmp_path: Path) -> None:
    root = branch(tmp_path, (BASE,), BASE)
    assert codes(root, BaselineOptions("missing")) == [("BRG-W301", None)]


def test_w301_sorts_after_every_finding_about_a_file(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK, "risks/R-0001-other.yaml": RISK})
    assert [code for code, _ in codes(tmp_path)] == ["BRG-E105", "BRG-E105", "BRG-W301"]


def test_without_options_nothing_is_compared_and_no_w301_appears(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK})
    assert lint(tmp_path).findings == ()


# -- brg lint -----------------------------------------------------------------------------------


def invoke(root: Path, *flags: str) -> tuple[int, str, str]:
    result = runner.invoke(app, ["lint", "--root", str(root), *flags])
    return result.exit_code, result.stdout, result.stderr


def test_the_cli_compares_with_the_default_branch_by_default(tmp_path: Path) -> None:
    root = branch(tmp_path, (MOVED_ON,), BASE)
    status, out, _ = invoke(root)
    assert status == 1
    assert out.startswith(f"error BRG-E310 {RISK_TWO_PATH}: ")
    assert "  Fix: Set the status to closed or superseded instead of deleting the file." in out


def test_the_cli_says_w301_for_a_plain_folder_and_still_exits_0(tmp_path: Path) -> None:
    write_linted_register(tmp_path, {RISK_PATH: RISK})
    status, out, _ = invoke(tmp_path)
    assert status == 0
    assert "warning BRG-W301 this branch: " in out


def test_require_baseline_makes_it_an_error_and_exits_1(tmp_path: Path) -> None:
    write_linted_register(tmp_path, {RISK_PATH: RISK})
    status, out, _ = invoke(tmp_path, "--require-baseline")
    assert status == 1
    assert "error BRG-E301 this branch: " in out


def test_the_default_branch_flag_names_the_branch_when_bearing_yaml_does_not(
    tmp_path: Path,
) -> None:
    root = branch(tmp_path, (MOVED_ON,), BASE)
    (root / "bearing.yaml").write_text("mode: live\n", encoding="utf-8")
    assert invoke(root)[1].startswith("warning BRG-W301")
    status, out, _ = invoke(root, "--default-branch", "main")
    assert status == 1
    assert "BRG-E310" in out


def test_the_flag_wins_over_bearing_yaml_end_to_end(tmp_path: Path) -> None:
    root = branch(tmp_path, (MOVED_ON,), BASE)
    git(root, "branch", "other", "main")
    (root / "bearing.yaml").write_text("mode: live\ndefault_branch: other\n", encoding="utf-8")
    status, out, _ = invoke(root, "--default-branch", "main")
    assert (status, "BRG-E310" in out) == (1, True)


@pytest.mark.parametrize("name", ["a..b", "a//b", "-x", "a b", "x.lock", "", "a" * 300])
def test_a_bad_branch_name_is_refused_with_exit_2_and_not_echoed(tmp_path: Path, name: str) -> None:
    root = branch(tmp_path, (BASE,), BASE)
    status, out, err = invoke(root, f"--default-branch={name}")
    assert status == 2
    assert "--default-branch" in err
    assert len(name) < 4 or name not in err
    assert out == ""


def test_a_bad_branch_name_that_holds_a_canary_never_appears(tmp_path: Path) -> None:
    root = branch(tmp_path, (BASE,), BASE)
    status, out, err = invoke(root, f"--default-branch={CANARY}..x")
    assert status == 2
    assert CANARY not in out + err


def test_no_output_or_log_carries_a_record_value_a_branch_name_or_a_host_path(
    tmp_path: Path,
) -> None:
    secret = RISK.replace("Attacker signs in with a stolen password", CANARY)
    secret_two = RISK_TWO.replace("Attacker signs in with a stolen password", CANARY)
    root = branch(
        tmp_path,
        ({RISK_PATH: secret}, {RISK_PATH: secret, RISK_TWO_PATH: secret_two}),
        {RISK_PATH: secret, "risks/R-0002-mine.yaml": secret_two, "risks/R-0001-dup.yaml": secret},
    )
    status, out, err = invoke(root, "--default-branch", "main")
    assert status == 1
    assert "BRG-E105" in out
    assert "BRG-E106" in out
    assert CANARY not in out + err
    assert str(tmp_path) not in out + err
    events = [json.loads(line) for line in err.splitlines() if line.startswith("{")]
    finished = [event for event in events if event.get("event") == "lint_finished"]
    assert finished
    assert set(finished[0]) == {
        "command",
        "exit_code",
        "errors",
        "warnings",
        "records",
        "event",
        "level",
        "logger",
        "request_id",
        "time",
    }


def test_lint_help_describes_both_options() -> None:
    shown = re.sub(r"\x1b\[[0-9;]*m", "", runner.invoke(app, ["lint", "--help"]).stdout)
    out = re.sub(r"[^a-z]", "", shown.lower())
    assert "defaultbranch" in out
    assert "requirebaseline" in out


def test_explain_shows_the_five_rules_and_the_open_pull_request_limit() -> None:
    for code in ["BRG-E105", "BRG-E106", "BRG-E310", "BRG-W301", "BRG-E301"]:
        result = runner.invoke(app, ["explain", code])
        assert result.exit_code == 0
        assert code in result.stdout
    assert "R101" in runner.invoke(app, ["explain", "BRG-E106"]).stdout
    assert "brg renumber" in runner.invoke(app, ["explain", "BRG-E106"]).stdout


def explained(code: str) -> list[str]:
    return runner.invoke(app, ["explain", code]).stdout.splitlines()


def test_explain_shows_the_history_of_a_git_example_before_its_files_for_e106_and_e310() -> None:
    for code in ["BRG-E106", "BRG-E310"]:
        lines = explained(code)
        failing = lines[lines.index("Failing example:") :]
        assert failing[1] == "  History:"
        assert failing[2].startswith("    1. main: risks/R-0001-stolen-password.yaml")
        assert "    HEAD is on a branch cut from commit 1 of main" in failing
        assert failing.index("  Working tree:") > failing.index("  History:")
        assert "  History:" in lines[: lines.index("Failing example:")]


def test_explain_lists_every_commit_of_the_history_in_order() -> None:
    failing = explained("BRG-E106")
    failing = failing[failing.index("Failing example:") :]
    first = next(i for i, line in enumerate(failing) if line.startswith("    1. main: "))
    assert failing[first + 1].startswith("    2. main: ")
    assert "risks/R-0002-reused-passwords.yaml" in failing[first + 1]


def test_explain_says_when_the_head_stays_on_the_trunk_the_trunk_name_and_the_required_flag() -> (
    None
):
    skipped = explained("BRG-W301")
    assert "    HEAD is on main" in skipped
    assert "    1. trunk: risks/R-0001-stolen-password.yaml" in skipped
    assert "    run with --require-baseline" not in skipped
    assert "    run with --require-baseline" in explained("BRG-E301")


def test_explain_shows_no_history_for_an_example_that_is_only_files() -> None:
    assert "  History:" not in explained("BRG-E105")
    assert "  Working tree:" not in explained("BRG-E105")
