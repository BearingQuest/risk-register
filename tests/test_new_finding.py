"""`brg new`, the finding path end to end (R19, R21 to R23, R25, R27) and R17's switch: the five
answers, the six sources, the scanner's finding ID (and nothing else about the scan), the dates, the
chain, linking, what is written and printed, and what is never echoed."""

from pathlib import Path

import pytest
from _canary import TOKEN, never_shown
from _new_setup import (
    CHAIN,
    FINDING_FILE,
    FINDING_TITLE,
    FINDING_WHAT,
    SCANNER,
    TODAY,
    StopAt,
    files,
    finding_answers,
    go,
    make_root,
    seed_risk,
    written,
)

from bearing_register.commands.new import run
from bearing_register.core import triage
from bearing_register.errors import PromptCancelledError, TooManyAttemptsError
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.runner import lint
from bearing_register.prompts import ScriptedPrompter
from bearing_register.register import parse_file
from bearing_register.schema.common import plain_tree
from bearing_register.schema.finding import Finding, FoundBy
from bearing_register.yamlio.loader import load_mapping

NO_RISK = ["Nothing covers it yet."]  # the reason, when the register has no risk to offer


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_root(tmp_path)


def finding_tree(folder: Path, name: str = FINDING_FILE) -> dict[str, object]:
    tree = plain_tree(load_mapping((folder / "findings" / name).read_bytes()))
    assert isinstance(tree, dict)
    return tree


def lint_counts(folder: Path) -> tuple[int, int, int]:
    result = lint(folder, BaselineOptions(None, True))
    return result.errors, result.warnings, result.records


def test_a_finding_with_no_risk_is_written_with_its_reason(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    prompter = ScriptedPrompter(finding_answers(found="2026-11-30", link=NO_RISK))
    assert run(root, TODAY, None, prompter) == 0
    assert list(written(root, "findings")) == [FINDING_FILE]
    assert finding_tree(root) == {
        "id": "F-0001",
        "status": "open",
        "title": FINDING_TITLE,
        "what_was_found": FINDING_WHAT,
        "found_by": "penetration_test",
        "found_on": "2026-11-30",
        "owner": "engineering",
        "created": "2026-12-20",
        "root_cause": {"causes": (CHAIN[0],), "status": "actionable"},
        "no_risk_reason": NO_RISK[0],
    }
    parsed = parse_file(Finding, (root / "findings" / FINDING_FILE).read_bytes())
    assert isinstance(parsed.result, Finding)
    assert prompter.prompts[1:] == [
        "1/5 Title: what was found, in a few words",
        "2/5 What was found? A few sentences: what the audit, test, scan or review reported.",
        "Enter a number",
        "4/5 When was it found? (YYYY-MM-DD, Enter for today)",
        "Enter a number",
        "Fix-by date, optional (YYYY-MM-DD, Enter to skip)",
        "Incident or ticket link, optional (https, Enter to skip)",
        "Step 1 of up to 5: What caused this?",
        "Can someone act on this directly? (y/n)",
        triage.REASON_QUESTION,
    ]
    out = capsys.readouterr().out.splitlines()
    assert out[-3:] == [
        f"Created findings/{FINDING_FILE}",
        "  status open · found by penetration test · no risk linked, reason recorded · "
        "root cause actionable, 1 step",
        "Next: commit it on this branch and open a pull request. brg lint checks it there.",
    ]
    assert lint_counts(root) == (0, 0, 1)


def test_the_six_sources_are_offered_in_the_order_of_r19(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    go(root, finding_answers(link=NO_RISK))
    assert (
        "3/5 Who or what found it?\n"
        "  1. External audit\n  2. Internal audit\n  3. Penetration test\n"
        "  4. Scanner\n  5. Access review\n  6. Other\n"
    ) in capsys.readouterr().out


@pytest.mark.parametrize(
    ("pick", "value"),
    [
        ("1", "external_audit"),
        ("2", "internal_audit"),
        ("3", "penetration_test"),
        ("5", "access_review"),
        ("6", "other"),
    ],
)
def test_each_source_but_the_scanner_is_written_without_a_scanner_question(
    root: Path, pick: str, value: str
) -> None:
    prompter = ScriptedPrompter(finding_answers(source=pick, link=NO_RISK))
    assert run(root, TODAY, None, prompter) == 0
    tree = finding_tree(root)
    assert tree["found_by"] == value
    assert "scanner_finding_id" not in tree
    assert not any("Scanner's finding ID" in prompt for prompt in prompter.prompts)
    assert lint_counts(root) == (0, 0, 1)


def test_the_source_values_are_the_schemas() -> None:
    assert [value for value, _ in triage.FOUND_BY] == [member.value for member in FoundBy]
    assert FoundBy.SCANNER.value == triage.SCANNER


# -- the scanner (R19) ---------------------------------------------------------------------------


def test_a_scanner_finding_stores_the_scanners_id_and_nothing_else_about_the_scan(
    root: Path,
) -> None:
    prompter = ScriptedPrompter(finding_answers(source=SCANNER, scanner_id="SC-1042", link=NO_RISK))
    assert run(root, TODAY, None, prompter) == 0
    tree = finding_tree(root)
    assert tree["found_by"] == "scanner"
    assert tree["scanner_finding_id"] == "SC-1042"
    assert tree["what_was_found"] == FINDING_WHAT  # no scan detail leaks into the text
    assert tree["title"] == FINDING_TITLE
    assert set(tree) == {
        "id", "status", "title", "what_was_found", "found_by", "found_on", "owner", "created",
        "scanner_finding_id", "root_cause", "no_risk_reason",
    }  # fmt: skip
    assert "Scanner's finding ID, as the scanner shows it" in prompter.prompts
    assert lint_counts(root) == (0, 0, 1)


def test_a_scanner_finding_cannot_be_written_without_the_id(root: Path) -> None:
    before = files(root)
    with pytest.raises(TooManyAttemptsError):
        go(root, [*finding_answers(source=SCANNER, scanner_id="")[:5], "", ""])
    assert files(root) == before


@pytest.mark.parametrize(
    "scanner_id",
    ["SC-1042", "CVE-2026-1234", "RHSA-2024:1234", "plugin#1", "a.b_c-d", "7", "x" * 100],
)
def test_a_scanner_id_of_the_allowed_characters_is_kept_and_lints_clean(
    root: Path, scanner_id: str
) -> None:
    go(root, finding_answers(source=SCANNER, scanner_id=scanner_id, link=NO_RISK))
    assert finding_tree(root)["scanner_finding_id"] == scanner_id
    assert lint_counts(root) == (0, 0, 1)


@pytest.mark.parametrize(
    "scanner_id",
    [
        f"two words {TOKEN}",
        f"{TOKEN}/path",
        f"https://example.org/{TOKEN}",
        f"{TOKEN}!",
        f"{TOKEN}é",
        "x" * 101 + TOKEN,
    ],
)
def test_a_scanner_id_outside_the_allowed_characters_is_asked_again_and_never_echoed(
    root: Path, scanner_id: str, capsys: pytest.CaptureFixture[str]
) -> None:
    given = finding_answers(source=SCANNER, scanner_id=scanner_id, link=NO_RISK)
    given[4:5] = [scanner_id, "SC-1042"]
    go(root, given)
    captured = capsys.readouterr()
    assert triage.NOT_A_SCANNER_ID in captured.err or "Keep it to 100 characters." in captured.err
    never_shown(scanner_id, captured.out, captured.err)
    assert finding_tree(root)["scanner_finding_id"] == "SC-1042"


# -- dates, links and the chain: the same rules as an issue --------------------------------------


def test_the_found_date_takes_enter_as_today_and_refuses_a_future_date(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = finding_answers(link=NO_RISK)
    given[4:5] = ["2026-12-21", ""]
    go(root, given)
    assert triage.AFTER_TODAY in capsys.readouterr().err
    assert "found_on: 2026-12-20\n" in written(root, "findings")[FINDING_FILE]


def test_the_fix_by_date_and_ticket_link_are_kept_when_valid(root: Path) -> None:
    go(
        root,
        finding_answers(
            fix_by="2027-01-31", ticket="https://tickets.example.org/SEC-7", link=NO_RISK
        ),
    )
    tree = finding_tree(root)
    assert tree["fix_by"] == "2027-01-31"
    assert tree["ticket_url"] == "https://tickets.example.org/SEC-7"
    assert lint_counts(root) == (0, 0, 1)


def test_a_finding_links_to_a_risk_and_leaves_the_risk_file_alone(root: Path) -> None:
    seed_risk(root)
    risk_file = next((root / "risks").iterdir())
    before = risk_file.read_bytes()
    go(root, finding_answers(link=["1"]))
    assert finding_tree(root)["risks"] == ("R-0001",)
    assert "no_risk_reason" not in finding_tree(root)
    assert risk_file.read_bytes() == before
    assert lint_counts(root) == (0, 0, 2)


def test_a_question_mark_in_the_chain_saves_the_finding_for_follow_up(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    go(root, finding_answers(chain=["?"], link=NO_RISK))
    assert finding_tree(root)["root_cause"] == {"causes": (), "status": "follow_up"}
    out = capsys.readouterr().out.splitlines()
    assert "root cause follow up, 0 steps" in out[-2]
    assert out[-1].startswith("Next: the root-cause chain is marked for follow-up.")


def test_a_link_in_a_cause_that_lint_would_refuse_is_asked_again(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = f"Described at https://bit.ly/{TOKEN}"
    go(root, finding_answers(chain=[bad, "The scan was never scheduled", "y"], link=NO_RISK))
    captured = capsys.readouterr()
    assert "That has a link brg can't accept" in captured.err
    never_shown(bad, captured.out, captured.err)
    assert lint_counts(root) == (0, 0, 1)


def test_a_finding_id_follows_the_highest_f_id_on_this_branch(root: Path) -> None:
    go(root, finding_answers(link=NO_RISK))
    go(root, finding_answers(title="Another finding", link=NO_RISK))
    assert sorted(written(root, "findings")) == [FINDING_FILE, "F-0002-another-finding.yaml"]


# -- stopping anywhere writes nothing ------------------------------------------------------------


def test_stopping_at_any_question_writes_nothing(root: Path) -> None:
    full = finding_answers(
        source=SCANNER,
        scanner_id="SC-1042",
        found="2026-11-30",
        fix_by="2026-12-31",
        ticket="https://tickets.example.org/SEC-7",
        link=NO_RISK,
    )
    before = files(root)
    for stop in range(len(full)):
        with pytest.raises(PromptCancelledError):
            run(root, TODAY, None, StopAt(full, stop))
        assert files(root) == before, stop
    assert go(root, full) == 0


# -- R17: switching a gap title to a finding -----------------------------------------------------


def test_a_switch_carries_the_typed_title_and_skips_the_title_question(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    title = "No backups of the payroll database"
    given = ["1", title, "2", *finding_answers()[2:-1], *NO_RISK]
    prompter = ScriptedPrompter(given)
    assert run(root, TODAY, None, prompter) == 0
    assert finding_tree(root, "F-0001-no-backups-of-the-payroll-database.yaml")["title"] == title
    assert [p for p in prompter.prompts if p.startswith("1/5")] == [
        "1/5 Title: what could go wrong, in a few words"
    ]
    assert lint_counts(root) == (0, 0, 1)
    capsys.readouterr()


def test_a_switch_mints_an_f_id_not_an_r_id(root: Path) -> None:
    seed_risk(root)
    given = ["1", "Lack of MFA", "2", *finding_answers()[2:-1], "1"]
    go(root, given)
    assert "findings/F-0001-lack-of-mfa.yaml" in files(root)
    assert finding_tree(root, "F-0001-lack-of-mfa.yaml")["risks"] == ("R-0001",)


def test_a_switch_that_stops_part_way_writes_nothing(root: Path) -> None:
    before = files(root)
    with pytest.raises(PromptCancelledError):
        go(root, ["1", "Lack of MFA", "2", FINDING_WHAT])
    assert files(root) == before


def test_the_menu_pick_and_the_switch_make_the_same_finding(root: Path, tmp_path: Path) -> None:
    other = make_root(tmp_path / "other")
    go(root, finding_answers(title="Lack of MFA", link=NO_RISK))
    go(other, ["1", "Lack of MFA", "2", *finding_answers()[2:-1], *NO_RISK])
    name = "F-0001-lack-of-mfa.yaml"
    assert written(root, "findings")[name] == written(other, "findings")[name]
