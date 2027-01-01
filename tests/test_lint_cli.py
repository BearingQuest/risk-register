"""brg lint and brg explain through the `brg` entry point (the Typer app).

R37: `brg explain <rule code>` shows the rule, why it exists and a passing and a failing example."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from _golden import write_linted_register, write_register
from _records import CANARY
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.lint import registry
from bearing_register.lint.examples import RISK, RISK_PATH, risk_with
from bearing_register.lint.registry import MILESTONE, RESERVED, RULES

runner = CliRunner()
pytestmark = pytest.mark.usefixtures("readable_default_branch")


@pytest.fixture(autouse=True)
def debug_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Log at DEBUG so the lint_finished event is written and can be checked."""
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")


@pytest.fixture(autouse=True)
def ci_like_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Typer draws colored, width-wrapped Rich panels under these variables, as in GitHub Actions;
    running every test here that way catches a message that only reads well on a plain terminal."""
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "80")


def log_events(stderr: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in stderr.splitlines() if line.startswith("{")]


# -- brg lint ----------------------------------------------------------------------------------


def test_a_clean_empty_register_exits_0_with_zero_totals(tmp_path: Path) -> None:
    write_linted_register(tmp_path, {})
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0 errors, 0 warnings in 0 records checked"


def test_a_folder_with_no_bearing_yaml_is_refused_and_nothing_else_is_printed(
    tmp_path: Path,
) -> None:
    write_register(tmp_path, {RISK_PATH: RISK})
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "brg lint: no bearing.yaml here; run brg init or pass --root" in result.stderr
    assert "Traceback" not in result.stderr
    assert "errors" not in result.stderr
    assert log_events(result.stderr)[-1]["error_type"] == "InputError"


def test_an_empty_folder_is_refused_too(tmp_path: Path) -> None:
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 2
    assert result.stdout == ""


def test_a_bearing_yaml_that_is_there_but_wrong_is_linted_not_refused(tmp_path: Path) -> None:
    write_register(tmp_path, {"bearing.yaml": "mode: nonsense\n"})
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "error BRG-E005 bearing.yaml" in result.stdout


def test_a_symlinked_bearing_yaml_is_linted_not_refused(tmp_path: Path) -> None:
    (tmp_path / "bearing.yaml").symlink_to(tmp_path / "nowhere.yaml")
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 1
    assert "BRG-E004 bearing.yaml" in result.stdout


def test_a_clean_register_with_a_record_counts_it(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK, "bearing.yaml": "mode: live\n"})
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0 errors, 0 warnings in 1 record checked"


def test_an_error_exits_1_and_prints_the_message_the_fix_and_the_totals(tmp_path: Path) -> None:
    write_linted_register(tmp_path, {RISK_PATH: risk_with("colour: red\n")})
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 1
    lines = result.stdout.splitlines()
    assert lines[0].startswith(f"error BRG-E102 {RISK_PATH}:11: ")
    assert lines[1].startswith("  Fix: ")
    assert lines[-1] == "1 error, 0 warnings in 1 record checked"


def test_records_checked_counts_files_that_failed_to_load_but_not_config_files(
    tmp_path: Path,
) -> None:
    write_register(
        tmp_path,
        {
            RISK_PATH: RISK,
            "risks/R-0002-b.yaml": "title: [unclosed\n",
            "bearing.yaml": "mode: live\n",
        },
    )
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.stdout.splitlines()[-1] == "1 error, 0 warnings in 2 records checked"


def test_an_unopenable_root_is_a_plain_message_and_the_usage_error_exit(tmp_path: Path) -> None:
    result = runner.invoke(app, ["lint", "--root", str(tmp_path / "missing")])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "brg lint: the register folder can't be opened" in result.stderr
    assert "Traceback" not in result.stderr
    assert log_events(result.stderr)[-1]["error_type"] == "RegisterFsError"


def test_without_root_it_lints_the_current_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_linted_register(tmp_path, {RISK_PATH: risk_with("colour: red\n")})
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["lint"]).exit_code == 1


def test_it_never_walks_up_to_find_a_register(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_register(
        tmp_path, {RISK_PATH: risk_with("colour: red\n"), "bearing.yaml": "mode: live\n"}
    )
    inner = tmp_path / "inner"
    inner.mkdir()
    (inner / "bearing.yaml").write_text("mode: live\n")
    monkeypatch.chdir(inner)
    result = runner.invoke(app, ["lint"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0 errors, 0 warnings in 0 records checked"


def test_the_log_carries_only_counts_beside_the_command_and_exit_code(tmp_path: Path) -> None:
    write_linted_register(tmp_path, {RISK_PATH: risk_with("colour: red\n")})
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    (event,) = [e for e in log_events(result.stderr) if e["event"] == "lint_finished"]
    assert event["command"] == "lint"
    assert (event["exit_code"], event["errors"], event["warnings"], event["records"]) == (
        1,
        1,
        0,
        1,
    )
    assert set(event) == {
        "command", "exit_code", "errors", "warnings", "records",
        "event", "level", "logger", "request_id", "time",
    }  # fmt: skip


def test_a_bad_log_level_is_a_plain_message_not_a_stack_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "LOUD")
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 2
    assert "brg lint: invalid configuration: log_level" in result.stderr


def test_a_record_value_never_reaches_stdout_stderr_or_the_log(tmp_path: Path) -> None:
    broken = {
        RISK_PATH: RISK.replace("Attacker signs in with a stolen password", CANARY)
        + f"description: {CANARY}\nurl: https://{CANARY}@example.com/{CANARY}\n"
        f"computed:\n  note: {CANARY}\n",
        "risks/R-0002-b.yaml": RISK.replace("likelihood: moderate", f"likelihood: {CANARY}"),
        "risks/R-0003-c.yaml": RISK.replace("horizon_months: 12", f"horizon_months: {CANARY}"),
        "risks/R-0004-d.yaml": RISK.replace("owner: security", f"owner: security\nowner: {CANARY}"),
        "risks/R-0005-e.yaml": f"title: [{CANARY}\n",
        "risks/R-0006-f.yaml": RISK.replace("title: Attacker", f"title: {CANARY}\ntitle: Attacker"),
        # a valid record whose title is the canary: lint must not read a value out of it either
        "risks/R-0007-g.yaml": RISK.replace("Attacker signs in with a stolen password", CANARY),
        "bearing.yaml": f"mode: {CANARY}\ncategories:\n  add:\n    - id: {CANARY}\n",
        "roles.yaml": f"roles:\n  {CANARY}:\n    members: [{CANARY}]\napprovals: {CANARY}\n",
        "appetite.yaml": f"categories:\n  {CANARY}:\n    medium_from: {CANARY}\n",
    }
    write_register(tmp_path, broken)
    result = runner.invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 1
    codes = {line.split()[1] for line in result.stdout.splitlines() if line.startswith("error")}
    assert len(codes) >= 5  # the file really is broken in several ways
    assert log_events(result.stderr)  # and the log was on, so its silence means something
    for stream in (result.stdout, result.stderr, result.output):
        assert CANARY not in stream
        assert CANARY.upper() not in stream


# -- brg explain -------------------------------------------------------------------------------


@pytest.mark.parametrize("spelling", ["BRG-E108", "brg-e108", "e108", "E108", " e108 "])
def test_explain_a_known_code_in_any_spelling(spelling: str) -> None:
    result = runner.invoke(app, ["explain", spelling])
    assert result.exit_code == 0
    rule = RULES["BRG-E108"]
    assert result.stdout.startswith(f"BRG-E108  error  {rule.title}\n")
    for part in ("Why: ", f"Fix: {rule.fix}", "Passing example:", "Failing example:", "computed:"):
        assert part in result.stdout


def test_explain_an_unknown_code_suggests_close_matches_and_is_a_usage_error() -> None:
    result = runner.invoke(app, ["explain", "E118"])
    assert result.exit_code == 2
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert lines[0] == "No rule BRG-E118."
    assert lines[1].startswith("Did you mean ")
    assert "BRG-E108" in lines[1]
    assert lines[-1] == "Run `brg explain --list` to see every rule."
    assert "\x1b" not in result.stderr
    assert "│" not in result.stderr


def test_explain_a_far_off_code_points_at_the_list() -> None:
    result = runner.invoke(app, ["explain", "zzzzzzzz"])
    assert result.exit_code == 2
    assert result.stderr.splitlines() == [
        "No rule BRG-ZZZZZZZZ.",
        "Run `brg explain --list` to see every rule.",
    ]


@pytest.mark.parametrize("code", sorted(RESERVED))
def test_explain_a_reserved_code_says_so_and_names_no_milestone(code: str) -> None:
    result = runner.invoke(app, ["explain", code.lower()])
    assert result.exit_code == 0
    assert result.stdout.strip() == f"{code} is reserved. It is not a rule yet."


def test_no_explain_output_names_a_milestone() -> None:
    for code in [*RULES, *RESERVED]:
        out = runner.invoke(app, ["explain", code]).stdout
        assert out
        assert not MILESTONE.search(out), code


def test_explain_list_prints_every_registered_code_and_title() -> None:
    result = runner.invoke(app, ["explain", "--list"])
    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        f"{rule.code}  {rule.severity}  {rule.title}" for rule in RULES.values()
    ]


def test_explain_with_no_code_and_no_list_is_a_usage_error() -> None:
    assert runner.invoke(app, ["explain"]).exit_code == 2


def test_explain_reads_the_registry_not_a_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    changed = replace(
        RULES["BRG-E108"], fix="CHANGED FIX", passing={"risks/p.yaml": "passing: CHANGED\n"}
    )
    monkeypatch.setitem(registry.RULES, "BRG-E108", changed)
    out = runner.invoke(app, ["explain", "e108"]).stdout
    assert "Fix: CHANGED FIX" in out
    assert "passing: CHANGED" in out


def test_explain_cuts_a_very_long_example_for_the_screen() -> None:
    out = runner.invoke(app, ["explain", "e004"]).stdout
    assert "cut for display" in out
    assert len(out) < 3000


def test_a_symlinked_record_folder_is_a_finding_and_exit_1_not_a_usage_error(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real"
    write_register(real, {"R-0001-x.yaml": RISK})
    root = tmp_path / "register"
    root.mkdir()
    (root / "bearing.yaml").write_text("mode: live\n")
    (root / "risks").symlink_to(real)
    result = runner.invoke(app, ["lint", "--root", str(root)])
    assert result.exit_code == 1
    lines = result.stdout.splitlines()
    assert lines[0].startswith("error BRG-E004 risks: A file or folder in the register")
    assert lines[-1] == "1 error, 0 warnings in 0 records checked"


def test_explain_e100_shows_the_default_sentence_and_every_variant() -> None:
    out = runner.invoke(app, ["explain", "e100"]).stdout
    assert "Why: A value at this field doesn't fit what the field allows." in out
    assert "Why (missing): A required field is missing, at this field." in out
    assert "Failing example:" in out
    assert "Failing (missing) example:" in out


def test_explain_shows_a_variants_own_fix_only_when_it_has_one() -> None:
    e201 = runner.invoke(app, ["explain", "e201"]).stdout
    assert "Fix: Add an active acceptance that names the risk" in e201
    assert "Fix (self): Name the record that replaces this one in `superseded_by`." in e201
    e200 = runner.invoke(app, ["explain", "e200"]).stdout
    assert "Fix: Add the field named.\n" in e200
    assert "Fix (condition): Add the field named, or change the field that requires it." in e200
    e100 = runner.invoke(app, ["explain", "e100"]).stdout
    assert "Why (missing):" in e100
    assert "Fix (" not in e100


def test_a_missing_field_and_a_wrong_value_get_their_own_sentences(tmp_path: Path) -> None:
    write_linted_register(tmp_path, {RISK_PATH: risk_with(drop="owner: security\n")})
    missing = runner.invoke(app, ["lint", "--root", str(tmp_path)]).stdout
    assert f"error BRG-E100 {RISK_PATH}:1: A required field is missing, at `owner`." in missing
    write_linted_register(
        tmp_path, {RISK_PATH: RISK.replace("likelihood: moderate", "likelihood: huge")}
    )
    wrong = runner.invoke(app, ["lint", "--root", str(tmp_path)]).stdout
    assert "A value at `likelihood` doesn't fit what the field allows." in wrong
    assert "huge" not in wrong


def test_explain_shows_a_rules_detail_and_a_lint_message_never_does(tmp_path: Path) -> None:
    out = runner.invoke(app, ["explain", "e111"]).stdout
    assert f"Detail: {RULES['BRG-E111'].detail}" in out
    assert "Detail:" not in runner.invoke(app, ["explain", "e104"]).stdout
    write_linted_register(tmp_path, {RISK_PATH: risk_with("related:\n  - R-0099\n")})
    linted = runner.invoke(app, ["lint", "--root", str(tmp_path)]).stdout
    assert "BRG-E111" in linted
    assert RULES["BRG-E111"].detail not in linted
    assert "failed to load" not in linted


def test_every_lint_message_is_one_sentence(tmp_path: Path) -> None:
    for code, shipped in RULES.items():
        for text in (shipped.why, *(variant.why for variant in shipped.variants.values())):
            assert not registry.SENTENCE_BREAK.search(text.strip()), code
