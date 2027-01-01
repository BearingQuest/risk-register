"""R94: every rule's passing example is clean, its failing example gives exactly its code, and
the failing output matches the golden file."""

import inspect
from pathlib import Path

import _golden
import pytest
from _golden import check_golden, run_example, write_register
from _records import CANARY, FIXTURES

from bearing_register.lint.examples import (
    RISK,
    RISK_PATH,
    RISK_TWO,
    RISK_TWO_PATH,
    risk_with,
    roles_with,
)
from bearing_register.lint.registry import RULES
from bearing_register.lint.report import render
from bearing_register.lint.runner import lint

CODES = sorted(RULES)
VARIANTS = [(code, kind) for code in CODES for kind in RULES[code].variants]


@pytest.mark.parametrize("code", CODES)
def test_the_passing_example_gives_no_finding_with_that_code(code: str, tmp_path: Path) -> None:
    result = run_example(tmp_path, RULES[code].passing)
    assert code not in {finding.code for finding in result.findings}


@pytest.mark.parametrize("code", CODES)
def test_the_failing_example_gives_exactly_that_code(code: str, tmp_path: Path) -> None:
    result = run_example(tmp_path, RULES[code].failing)
    assert {finding.code for finding in result.findings} == {code}


@pytest.mark.parametrize("code", CODES)
def test_the_failing_output_matches_its_golden_file(
    code: str, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    result = run_example(tmp_path, RULES[code].failing)
    check_golden(request, code, render(result))


@pytest.mark.parametrize(("code", "kind"), VARIANTS)
def test_a_variants_failing_example_gives_that_code_and_kind(
    code: str, kind: str, tmp_path: Path
) -> None:
    result = run_example(tmp_path, RULES[code].variants[kind].failing)
    assert {(finding.code, finding.kind) for finding in result.findings} == {(code, kind)}


@pytest.mark.parametrize(("code", "kind"), VARIANTS)
def test_a_variants_failing_output_matches_its_golden_file(
    code: str, kind: str, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    result = run_example(tmp_path, RULES[code].variants[kind].failing)
    check_golden(request, f"{code}.{kind}", render(result))


def test_the_default_example_of_a_rule_with_variants_gives_no_kind(tmp_path: Path) -> None:
    for code in {code for code, _ in VARIANTS}:
        result = run_example(tmp_path, RULES[code].failing)
        assert {finding.kind for finding in result.findings} == {""}


class FakeRequest:
    """Stands in for pytest's `request`; only `config.getoption` is used."""

    def __init__(self, update: bool) -> None:
        self.config = self
        self.update = update

    def getoption(self, name: str) -> bool:
        assert name == "--update-golden"
        return self.update


def test_every_rule_has_a_golden_file_and_no_golden_file_is_stray() -> None:
    expected = sorted([*CODES, *(f"{code}.{kind}" for code, kind in VARIANTS)])
    assert sorted(path.stem for path in _golden.GOLDEN.glob("*.txt")) == expected


def test_the_golden_check_fails_on_drift_and_on_a_missing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_golden, "GOLDEN", tmp_path)
    (tmp_path / "BRG-E100.txt").write_text("old output\n", encoding="utf-8")
    check_golden(FakeRequest(False), "BRG-E100", "old output")  # type: ignore[arg-type]
    with pytest.raises(AssertionError, match="drifted"):
        check_golden(FakeRequest(False), "BRG-E100", "new output")  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError):
        check_golden(FakeRequest(False), "BRG-E102", "anything")  # type: ignore[arg-type]


def test_update_golden_rewrites_the_file_so_the_next_check_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_golden, "GOLDEN", tmp_path)
    check_golden(FakeRequest(True), "BRG-E100", "fresh output")  # type: ignore[arg-type]
    assert (tmp_path / "BRG-E100.txt").read_text(encoding="utf-8") == "fresh output\n"
    check_golden(FakeRequest(False), "BRG-E100", "fresh output")  # type: ignore[arg-type]


def test_the_golden_test_really_calls_the_golden_check() -> None:
    """Without this, deleting the call would leave every rule test green and the goldens unused."""
    source = inspect.getsource(test_the_failing_output_matches_its_golden_file)
    assert "check_golden(" in source
    assert "render(" in source


# -- the record rules: E104, E111, E006 ------------------------------------------------------


def found(root: Path, code: str) -> list[tuple[str | None, str, int | None]]:
    return [
        (finding.path, finding.field, finding.line)
        for finding in lint(root).findings
        if finding.code == code
    ]


def test_e104_compares_the_whole_id_not_just_the_prefix(tmp_path: Path) -> None:
    """R8: a file whose name's ID differs from the ID inside it is an error."""
    write_register(tmp_path, {"risks/R-0002-stolen-password.yaml": RISK})
    assert found(tmp_path, "BRG-E104") == [("risks/R-0002-stolen-password.yaml", "id", 1)]


def test_e104_is_silent_when_the_name_and_the_id_agree(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK, RISK_TWO_PATH: RISK_TWO})
    assert found(tmp_path, "BRG-E104") == []


def test_e104_does_not_run_on_a_file_that_failed_to_load(tmp_path: Path) -> None:
    write_register(tmp_path, {"risks/R-0002-x.yaml": "id: [unclosed\n"})
    assert found(tmp_path, "BRG-E104") == []


# Every Ref field of the `full` fixture points at a record the fixture doesn't hold, except the
# ones that name the fixture's own R-0001. One entry per field the rule must check.
FULL_DANGLING = [
    ("acceptances/A-0001-stolen-password.yaml", "supersedes"),
    ("acceptances/A-0001-stolen-password.yaml", "superseded_by"),
    ("controls/C-0001-password-manager.yaml", "superseded_by"),
    ("findings/F-0001-open-admin-port.yaml", "superseded_by"),
    ("issues/I-0001-backup-restore-failed.yaml", "risks[1]"),
    ("issues/I-0001-backup-restore-failed.yaml", "superseded_by"),
    ("risks/R-0001-stolen-password.yaml", "response.secondary_risks[0]"),
    ("risks/R-0001-stolen-password.yaml", "parent"),
    ("risks/R-0001-stolen-password.yaml", "related[0]"),
    ("risks/R-0001-stolen-password.yaml", "related[1]"),
    ("risks/R-0001-stolen-password.yaml", "superseded_by"),
]


def test_e111_checks_every_ref_field_and_not_the_ones_that_resolve() -> None:
    assert sorted((path, field) for path, field, _ in found(FIXTURES / "full", "BRG-E111")) == (
        sorted(FULL_DANGLING)
    )


def test_e111_reports_the_line_of_the_reference() -> None:
    lines = {(path, field): line for path, field, line in found(FIXTURES / "full", "BRG-E111")}
    assert lines[("risks/R-0001-stolen-password.yaml", "parent")] == 70
    assert lines[("risks/R-0001-stolen-password.yaml", "related[1]")] == 71
    assert lines[("issues/I-0001-backup-restore-failed.yaml", "risks[1]")] == 8


def test_e111_counts_a_record_that_failed_to_load_as_present(tmp_path: Path) -> None:
    write_register(
        tmp_path,
        {RISK_PATH: risk_with("related:\n  - R-0002\n"), RISK_TWO_PATH: "id: [unclosed\n"},
    )
    codes = [finding.code for finding in lint(tmp_path).findings]
    assert codes == ["BRG-E001"]


def test_e111_counts_a_record_whose_file_name_and_id_disagree_as_present(tmp_path: Path) -> None:
    write_register(
        tmp_path,
        {RISK_PATH: risk_with("related:\n  - R-0002\n"), "risks/R-0002-x.yaml": RISK_TWO},
    )
    assert found(tmp_path, "BRG-E111") == []
    write_register(
        tmp_path,
        {
            RISK_PATH: risk_with("related:\n  - R-0003\n"),
            "risks/R-0002-x.yaml": RISK_TWO.replace("R-0002", "R-0003"),
        },
    )
    assert found(tmp_path, "BRG-E111") == []
    assert found(tmp_path, "BRG-E104") == [("risks/R-0002-x.yaml", "id", 1)]


def test_e111_flags_a_reference_when_the_target_is_absent(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: risk_with("related:\n  - R-0002\n")})
    assert found(tmp_path, "BRG-E111") == [(RISK_PATH, "related[0]", 12)]


FULL_OWNERS = [
    ("findings/F-0001-open-admin-port.yaml", "owner"),
    ("issues/I-0001-backup-restore-failed.yaml", "owner"),
    ("risks/R-0001-stolen-password.yaml", "treatment.actions[0].owner"),
]


def test_e006_flags_a_record_owner_and_a_treatment_action_owner_not_in_roles(
    tmp_path: Path,
) -> None:
    root = write_register(tmp_path, {"roles.yaml": roles_with("security")})
    for folder in (FIXTURES / "full").iterdir():
        for file in folder.glob("*.yaml"):
            write_register(root, {f"{folder.name}/{file.name}": file.read_text(encoding="utf-8")})
    assert sorted((path, field) for path, field, _ in found(root, "BRG-E006")) == FULL_OWNERS


def test_e006_is_skipped_when_roles_yaml_is_absent(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK})
    assert lint(tmp_path).findings == ()


def test_e006_is_skipped_when_roles_yaml_is_invalid_and_e005_says_why(tmp_path: Path) -> None:
    write_register(tmp_path, {RISK_PATH: RISK, "roles.yaml": "roles: [not, a, block]\n"})
    codes = {finding.code for finding in lint(tmp_path).findings}
    assert codes == {"BRG-E005"}


def test_the_record_rules_never_print_a_role_or_an_id_from_the_file(tmp_path: Path) -> None:
    role = f"{CANARY[:6]}-role"
    write_register(
        tmp_path,
        {
            "roles.yaml": roles_with("security"),
            "risks/R-0007-x.yaml": RISK.replace("owner: security", f"owner: {role}").replace(
                "R-0001", "R-0042"
            )
            + "related:\n  - R-0099\n",
        },
    )
    out = render(lint(tmp_path))
    assert {"BRG-E006", "BRG-E104", "BRG-E111"} <= {
        finding.code for finding in lint(tmp_path).findings
    }
    for text in (role, "R-0042", "R-0099", "R-0007"[2:]):
        assert text not in out.replace("risks/R-0007-x.yaml", "")


def test_findings_come_out_in_one_order_not_loader_findings_then_check_findings(
    tmp_path: Path,
) -> None:
    write_register(
        tmp_path,
        {
            "roles.yaml": "roles: [not, a, block]\n",
            "risks/R-0001-a.yaml": risk_with("related:\n  - R-0099\n"),
            "risks/R-0003-b.yaml": "id: [unclosed\n",
            "risks/R-0005-c.yaml": risk_with("related:\n  - R-0098\n").replace("R-0001", "R-0005"),
            "issues/I-0001-d.yaml": "id: [unclosed\n",
        },
    )
    placed = [(finding.code, finding.path) for finding in lint(tmp_path).findings]
    assert placed == [
        ("BRG-E005", "roles.yaml"),
        ("BRG-E005", "roles.yaml"),
        ("BRG-E005", "roles.yaml"),
        ("BRG-E111", "risks/R-0001-a.yaml"),
        ("BRG-E001", "risks/R-0003-b.yaml"),
        ("BRG-E111", "risks/R-0005-c.yaml"),
        ("BRG-E001", "issues/I-0001-d.yaml"),
    ]
