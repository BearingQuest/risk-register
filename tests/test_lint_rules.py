"""R94: every rule's passing example is clean, its failing example gives exactly its code, and
the failing output matches the golden file."""

import inspect
from pathlib import Path

import _golden
import pytest
from _golden import check_golden, write_register

from bearing_register.lint.registry import RULES
from bearing_register.lint.report import render
from bearing_register.lint.runner import lint

CODES = sorted(RULES)


@pytest.mark.parametrize("code", CODES)
def test_the_passing_example_gives_no_finding_with_that_code(code: str, tmp_path: Path) -> None:
    result = lint(write_register(tmp_path, RULES[code].passing))
    assert code not in {finding.code for finding in result.findings}


@pytest.mark.parametrize("code", CODES)
def test_the_failing_example_gives_exactly_that_code(code: str, tmp_path: Path) -> None:
    result = lint(write_register(tmp_path, RULES[code].failing))
    assert {finding.code for finding in result.findings} == {code}


@pytest.mark.parametrize("code", CODES)
def test_the_failing_output_matches_its_golden_file(
    code: str, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    result = lint(write_register(tmp_path, RULES[code].failing))
    check_golden(request, code, render(result))


class FakeRequest:
    """Stands in for pytest's `request`; only `config.getoption` is used."""

    def __init__(self, update: bool) -> None:
        self.config = self
        self.update = update

    def getoption(self, name: str) -> bool:
        assert name == "--update-golden"
        return self.update


def test_every_rule_has_a_golden_file_and_no_golden_file_is_stray() -> None:
    assert sorted(path.stem for path in _golden.GOLDEN.glob("*.txt")) == CODES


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
