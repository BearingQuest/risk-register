"""The lint message format (R35), the totals line (R39) and the exit status (R36)."""

from dataclasses import replace

import pytest

from bearing_register.lint import registry
from bearing_register.lint.registry import RULES
from bearing_register.lint.report import Finding, LintResult, render, render_finding, totals
from bearing_register.lint.runner import exit_status

WARNING = "BRG-W999"


@pytest.fixture
def warning_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """PR 5 ships no warning rule; this one lets the warning paths be tested."""
    shipped = RULES["BRG-E100"]
    made = replace(shipped, code=WARNING, severity="warning", why="Careful at {field}.")
    monkeypatch.setitem(registry.RULES, WARNING, made)


def test_a_message_is_severity_code_place_sentence_then_a_fix_line() -> None:
    text = render_finding(Finding("BRG-E108", "risks/R-0001-x.yaml", 12, "computed"))
    first, second = text.split("\n")
    assert first == (
        "error BRG-E108 risks/R-0001-x.yaml:12: "
        "A `computed` block was typed by hand, but brg writes it."
    )
    assert second == "  Fix: Remove the `computed` block; brg writes it."


def test_no_line_shows_the_path_alone() -> None:
    assert render_finding(Finding("BRG-E103", "risks/x.md")).startswith(
        "error BRG-E103 risks/x.md: "
    )


def test_a_branch_level_finding_says_this_branch() -> None:
    assert render_finding(Finding("BRG-E108", None)).startswith("error BRG-E108 this branch: ")


def test_the_field_name_fills_the_token_and_an_empty_one_reads_this_file() -> None:
    assert "at `owner` doesn't" in render_finding(Finding("BRG-E100", "risks/x.yaml", 1, "owner"))
    assert "at this file doesn't" in render_finding(Finding("BRG-E100", "risks/x.yaml", 1, ""))


@pytest.mark.parametrize("field", ["a b", "title\nforged: line", "x`y", "$(x)", "é"])
def test_a_field_that_isnt_a_plain_path_is_not_printed(field: str) -> None:
    text = render_finding(Finding("BRG-E100", "risks/x.yaml", 1, field))
    assert field not in text
    assert "at this file doesn't" in text


def test_a_kind_picks_the_variant_sentence_and_an_unknown_kind_the_default() -> None:
    missing = render_finding(Finding("BRG-E100", "risks/x.yaml", 1, "owner", "missing"))
    assert "A required field is missing, at `owner`." in missing
    for kind in ("", "invalid", "title\nforged"):
        text = render_finding(Finding("BRG-E100", "risks/x.yaml", 1, "owner", kind))
        assert "A value at `owner` doesn't fit what the field allows." in text
        assert "forged" not in text


def test_the_self_variant_renders_its_own_fix_and_a_variant_without_one_the_rules() -> None:
    own = render_finding(Finding("BRG-E201", "issues/I-0001-x.yaml", 9, "superseded_by", "self"))
    assert (
        own.splitlines()[1] == "  Fix: Name the record that replaces this one in `superseded_by`."
    )
    base = render_finding(Finding("BRG-E201", "risks/R-0001-x.yaml", 3, "status"))
    assert base.splitlines()[1] == f"  Fix: {RULES['BRG-E201'].fix}"
    assert "acceptance" not in own
    condition = render_finding(Finding("BRG-E200", "risks/R-0001-x.yaml", 1, "x", "condition"))
    assert condition.splitlines()[1] == (
        "  Fix: Add the field named, or change the field that requires it."
    )
    for kind in ("", "unknown"):
        base = render_finding(Finding("BRG-E200", "risks/R-0001-x.yaml", 1, "category", kind))
        assert base.splitlines()[1] == "  Fix: Add the field named."


def test_keyed_and_indexed_field_paths_are_printed() -> None:
    text = render_finding(Finding("BRG-E005", "appetite.yaml", 3, "categories.<key>.high_from[0]"))
    assert "`categories.<key>.high_from[0]`" in text


def test_control_characters_in_a_path_are_escaped() -> None:
    text = render_finding(Finding("BRG-E103", "risks/a\x1b[31m\nb.yaml"))
    assert "\x1b" not in text
    assert text.count("\n") == 1  # only the break before the Fix line
    assert "risks/a\\x1b[31m\\nb.yaml" in text


@pytest.mark.parametrize(
    ("errors", "warnings", "records", "expected"),
    [
        (0, 0, 0, "0 errors, 0 warnings in 0 records checked"),
        (1, 1, 1, "1 error, 1 warning in 1 record checked"),
        (2, 1, 14, "2 errors, 1 warning in 14 records checked"),
        (1, 2, 2, "1 error, 2 warnings in 2 records checked"),
    ],
)
def test_the_totals_line_has_the_right_singular_and_plural(
    errors: int, warnings: int, records: int, expected: str
) -> None:
    assert totals(LintResult((), errors, warnings, records)) == expected


def test_the_report_is_the_messages_in_order_then_the_totals_as_the_last_line() -> None:
    findings = (Finding("BRG-E102", "risks/b.yaml", 2), Finding("BRG-E100", "risks/a.yaml", 1))
    lines = render(LintResult.of(findings, 3)).split("\n")
    assert [line.split()[1] for line in lines if line.startswith("error")] == [
        "BRG-E102",
        "BRG-E100",
    ]
    assert lines[-1] == "2 errors, 0 warnings in 3 records checked"


def test_an_error_gives_exit_1(warning_rule: None) -> None:
    assert exit_status(LintResult.of((Finding("BRG-E100", "risks/x.yaml", 1),), 1)) == 1


def test_a_warning_alone_gives_exit_0(warning_rule: None) -> None:
    result = LintResult.of((Finding(WARNING, "risks/x.yaml", 1),), 1)
    assert (result.errors, result.warnings) == (0, 1)
    assert exit_status(result) == 0
    assert render(result).startswith(f"warning {WARNING} risks/x.yaml:1: ")
    assert totals(result) == "0 errors, 1 warning in 1 record checked"


def test_a_warning_beside_an_error_still_fails(warning_rule: None) -> None:
    result = LintResult.of((Finding(WARNING, "a"), Finding("BRG-E100", "b")), 2)
    assert exit_status(result) == 1


def test_no_findings_gives_exit_0() -> None:
    assert exit_status(LintResult((), 0, 0, 0)) == 0
