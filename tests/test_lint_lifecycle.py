"""BRG-E200 and BRG-E201 on registers written to a tmp_path (R40), and the fixture sets."""

import shutil
from pathlib import Path

import pytest
from _golden import write_register
from _records import CANARY, FIXTURES, fixture_text

from bearing_register.core.ids import RecordType
from bearing_register.lint.examples import (
    ACCEPTANCE,
    ACCEPTANCE_PATH,
    ACCEPTED_RISK,
    ISSUE,
    ISSUE_PATH,
    RISK,
    RISK_PATH,
    risk_with,
)
from bearing_register.lint.report import render
from bearing_register.lint.runner import lint

CLOSED_ISSUE = ISSUE.replace("status: open", "status: closed")
NO_REASON = 'no_risk_reason: "Recorded for the audit trail."\n'


def found(root: Path, code: str) -> list[tuple[str | None, str, int | None, str]]:
    return [
        (finding.path, finding.field, finding.line, finding.kind)
        for finding in lint(root).findings
        if finding.code == code
    ]


# -- BRG-E200 ----------------------------------------------------------------------------------


def test_e200_names_the_field_path_and_the_line(tmp_path: Path) -> None:
    no_rationale = ACCEPTED_RISK.replace(
        '  rationale: "The cost of a fix outweighs the exposure."\n', ""
    )
    write_register(tmp_path, {RISK_PATH: no_rationale, ACCEPTANCE_PATH: ACCEPTANCE})
    assert found(tmp_path, "BRG-E200") == [(RISK_PATH, "response.rationale", 13, "")]


def test_e200_names_a_list_item_in_a_treatment_action(tmp_path: Path) -> None:
    risk = risk_with(
        "assessment:\n  target_residual:\n    likelihood: low\n    impact: low\n"
        "response:\n  kind: mitigate\ntreatment:\n  actions:\n"
        '    - description: "Roll out the password manager."\n'
    )
    write_register(tmp_path, {RISK_PATH: risk})
    assert found(tmp_path, "BRG-E200") == [
        (RISK_PATH, "treatment.actions[0].owner", 19, "condition"),
        (RISK_PATH, "treatment.actions[0].milestones", 19, "condition"),
    ]


def test_e200_condition_variant_message(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: risk_with("response:\n  kind: transfer\n")})
    assert render(lint(tmp_path)).splitlines()[0] == (
        "error BRG-E200 risks/R-0001-stolen-password.yaml:11: "
        "Another field's value requires `response.transfer`, and it is missing."
    )


def test_a_closed_issue_with_neither_risks_nor_a_reason_fails(tmp_path: Path) -> None:
    write_register(tmp_path, {ISSUE_PATH: CLOSED_ISSUE.replace(NO_REASON, "")})
    assert found(tmp_path, "BRG-E200") == [(ISSUE_PATH, "risks", 1, "")]


def test_a_closed_issue_with_a_reason_passes(tmp_path: Path) -> None:
    write_register(tmp_path, {ISSUE_PATH: CLOSED_ISSUE})
    assert found(tmp_path, "BRG-E200") == []


def test_an_unassessed_risk_can_be_closed_and_superseded(tmp_path: Path) -> None:
    closed = RISK.replace("status: identified", "status: closed")
    write_register(tmp_path, {RISK_PATH: closed})
    assert found(tmp_path, "BRG-E200") == []
    superseded = RISK.replace("status: identified", "status: superseded")
    write_register(tmp_path, {RISK_PATH: superseded})
    assert found(tmp_path, "BRG-E200") == [(RISK_PATH, "superseded_by", 1, "")]
    write_register(tmp_path, {RISK_PATH: superseded + "superseded_by: R-0002\n"})
    assert found(tmp_path, "BRG-E200") == []


def test_a_scanner_finding_without_its_scanner_id_fails(tmp_path: Path) -> None:
    finding = fixture_text("minimal", RecordType.FINDING).replace(
        "scanner_finding_id: SC-1042\n", ""
    )
    write_register(tmp_path, {"findings/F-0001-open-admin-port.yaml": finding})
    assert found(tmp_path, "BRG-E200") == [
        ("findings/F-0001-open-admin-port.yaml", "scanner_finding_id", 1, "condition")
    ]


def test_e200_does_not_run_on_a_file_that_failed_to_load(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: "id: [unclosed\n"})
    assert found(tmp_path, "BRG-E200") == []


# -- BRG-E201 ----------------------------------------------------------------------------------


def test_e201_accepted_needs_an_active_acceptance(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: ACCEPTED_RISK})
    assert found(tmp_path, "BRG-E201") == [(RISK_PATH, "status", 3, "")]
    write_register(tmp_path, {ACCEPTANCE_PATH: ACCEPTANCE})
    assert found(tmp_path, "BRG-E201") == []


def test_e201_monitored_needs_no_acceptance(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: ACCEPTED_RISK.replace("accepted", "monitored")})
    assert found(tmp_path, "BRG-E201") == []


@pytest.mark.parametrize("status", ["closed", "superseded"])
def test_e201_closed_and_superseded_acceptances_do_not_count(tmp_path: Path, status: str) -> None:
    acceptance = ACCEPTANCE.replace("status: active", f"status: {status}")
    acceptance += "superseded_by: A-0002\n"
    write_register(tmp_path, {RISK_PATH: ACCEPTED_RISK, ACCEPTANCE_PATH: acceptance})
    assert found(tmp_path, "BRG-E201") == [(RISK_PATH, "status", 3, "")]


def test_e201_an_acceptance_for_another_risk_does_not_count(tmp_path: Path) -> None:
    other = ACCEPTANCE.replace("risk: R-0001", "risk: R-0002")
    write_register(tmp_path, {RISK_PATH: ACCEPTED_RISK, ACCEPTANCE_PATH: other})
    assert [item[1] for item in found(tmp_path, "BRG-E201")] == ["status"]


def test_e201_stays_quiet_when_an_acceptance_failed_to_load(tmp_path: Path) -> None:
    write_register(
        tmp_path,
        {RISK_PATH: ACCEPTED_RISK, "acceptances/A-0001-unreadable.yaml": "id: [unclosed\n"},
    )
    assert found(tmp_path, "BRG-E201") == []


def test_e201_superseded_by_itself(tmp_path: Path) -> None:
    own = CLOSED_ISSUE.replace("status: closed", "status: superseded")
    write_register(tmp_path, {ISSUE_PATH: own + "superseded_by: I-0001\n"})
    assert found(tmp_path, "BRG-E201") == [(ISSUE_PATH, "superseded_by", 9, "self")]


def test_e201_superseded_by_another_record_is_fine(tmp_path: Path) -> None:
    other = CLOSED_ISSUE.replace("status: closed", "status: superseded")
    write_register(
        tmp_path,
        {
            ISSUE_PATH: other + "superseded_by: I-0002\n",
            "issues/I-0002-backup-restore-failed.yaml": ISSUE.replace("I-0001", "I-0002"),
        },
    )
    assert found(tmp_path, "BRG-E201") == []


def test_e201_looks_only_at_superseded_records(tmp_path: Path) -> None:
    write_register(tmp_path, {ISSUE_PATH: CLOSED_ISSUE + "superseded_by: I-0001\n"})
    assert found(tmp_path, "BRG-E201") == []


# -- both -------------------------------------------------------------------------------------


def test_lifecycle_findings_never_echo_a_value(tmp_path: Path) -> None:
    risk = RISK.replace("Attacker signs in with a stolen password", CANARY)
    risk = risk.replace("status: identified", "status: accepted")
    issue = CLOSED_ISSUE.replace("Nightly backup failed to restore in a test", CANARY)
    write_register(tmp_path, {RISK_PATH: risk, ISSUE_PATH: issue.replace(NO_REASON, "")})
    output = render(lint(tmp_path))
    assert "BRG-E200" in output and "BRG-E201" in output
    assert CANARY not in output


def test_lifecycle_findings_are_in_one_order(tmp_path: Path) -> None:
    assessing = RISK.replace("status: identified", "status: assessing")
    write_register(
        tmp_path,
        {
            RISK_PATH: assessing,
            "risks/R-0002-reused-passwords.yaml": assessing.replace("R-0001", "R-0002"),
            ISSUE_PATH: CLOSED_ISSUE.replace(NO_REASON, ""),
        },
    )
    assert [(f.path, f.code, f.field) for f in lint(tmp_path).findings] == [
        (RISK_PATH, "BRG-E200", "category"),
        ("risks/R-0002-reused-passwords.yaml", "BRG-E200", "category"),
        (ISSUE_PATH, "BRG-E200", "risks"),
    ]


# -- the fixtures -----------------------------------------------------------------------------


def test_the_minimal_fixture_set_lints_with_no_errors() -> None:
    result = lint(FIXTURES / "minimal")
    assert result.findings == ()
    assert result.records == 5


# The records the `full` set points at but doesn't hold.
FULL_TARGETS = [
    (RecordType.RISK, 2),
    (RecordType.RISK, 3),
    (RecordType.RISK, 4),
    (RecordType.RISK, 5),
    (RecordType.ISSUE, 2),
    (RecordType.FINDING, 2),
    (RecordType.CONTROL, 2),
    (RecordType.ACCEPTANCE, 2),
    (RecordType.ACCEPTANCE, 9),
]


def test_the_full_fixture_set_lints_with_no_errors(tmp_path: Path) -> None:
    """Its links need targets; each is the minimal record of its type with the ID changed."""
    shutil.copytree(FIXTURES / "full", tmp_path, dirs_exist_ok=True)
    for record_type, number in FULL_TARGETS:
        stub = f"{record_type.prefix}-{number:04d}"
        text = fixture_text("minimal", record_type).replace(
            f"id: {record_type.prefix}-0001", f"id: {stub}"
        )
        write_register(tmp_path, {f"{record_type.folder}/{stub}-stub.yaml": text})
    result = lint(tmp_path)
    assert result.findings == ()
    assert result.records == 5 + len(FULL_TARGETS)
