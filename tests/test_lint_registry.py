"""The rule registry: what it refuses at import, and that the shipped rules are well formed."""

import re
from pathlib import Path

import pytest

from bearing_register.lint import registry
from bearing_register.lint.registry import CODE_PATTERN, RESERVED, RULES, rule

SRC = Path(__file__).parent.parent / "src" / "bearing_register"
EXAMPLE = {"risks/R-0001-x.yaml": "id: R-0001\n"}
GOOD = {
    "area": "setup",
    "title": "t",
    "why": "w",
    "fix": "Do this.",
    "passing": EXAMPLE,
    "failing": EXAMPLE,
}


@pytest.fixture
def fresh(monkeypatch: pytest.MonkeyPatch) -> dict[str, registry.Rule]:
    """An empty registry, so a test can register a code the shipped rules already hold."""
    empty: dict[str, registry.Rule] = {}
    monkeypatch.setattr(registry, "RULES", empty)
    return empty


def register(code: str = "BRG-E150", **changes: object) -> None:
    rule(code, **{**GOOD, **changes})(lambda: None)  # type: ignore[arg-type]


def test_a_good_registration_is_kept_with_severity_from_the_code(fresh: dict) -> None:
    register("BRG-E150")
    register("BRG-W150")
    assert fresh["BRG-E150"].severity == "error"
    assert fresh["BRG-W150"].severity == "warning"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"fix": ""}, "no Fix"),
        ({"fix": "   "}, "no Fix"),
        ({"passing": {}}, "needs a passing"),
        ({"failing": {}}, "needs a passing"),
        ({"area": "lifecycle"}, "outside the lifecycle group"),
        ({"area": "content"}, "outside the content group"),
    ],
)
def test_a_bad_registration_fails(fresh: dict, changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        register(**changes)
    assert not fresh


@pytest.mark.parametrize("code", ["BRG-X100", "BRG-E10", "BRG-E1000", "brg-e100", "E100", ""])
def test_a_code_that_doesnt_match_the_pattern_fails(fresh: dict, code: str) -> None:
    with pytest.raises(ValueError, match="not a rule code"):
        register(code)


def test_the_decorated_function_is_the_rules_check_and_comes_back_unchanged(fresh: dict) -> None:
    def check(register: object) -> tuple[()]:
        return ()

    assert rule("BRG-E150", **GOOD)(check) is check  # type: ignore[arg-type,type-var]
    assert fresh["BRG-E150"].check is check


def test_a_rule_without_a_check_of_its_own_finds_nothing(fresh: dict) -> None:
    kept = registry.Rule("BRG-E150", "error", "setup", "t", "w", "Do.", EXAMPLE, EXAMPLE)
    assert kept.check is registry.no_findings
    assert list(kept.check(None)) == []  # type: ignore[arg-type]


def test_a_variant_for_a_known_kind_is_kept(fresh: dict) -> None:
    variant = registry.Variant("Missing at {field}.", EXAMPLE)
    register(variants={"missing": variant})
    assert fresh["BRG-E150"].variants == {"missing": variant}


@pytest.mark.parametrize(
    ("kind", "variant", "message"),
    [
        ("invalid", registry.Variant("w", EXAMPLE), "not a problem kind"),
        ("title\nforged", registry.Variant("w", EXAMPLE), "not a problem kind"),
        ("missing", registry.Variant("w", {}), "needs a failing example"),
        ("missing", registry.Variant("{other}", EXAMPLE), "can't fill"),
        ("missing", registry.Variant("{", EXAMPLE), "can't fill"),
        ("missing", registry.Variant("{0}", EXAMPLE), "can't fill"),
    ],
)
def test_a_bad_variant_fails_and_registers_nothing(
    fresh: dict, kind: str, variant: registry.Variant, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        register(variants={kind: variant})
    assert not fresh


def test_a_duplicate_code_fails(fresh: dict) -> None:
    register()
    with pytest.raises(ValueError, match="already registered"):
        register()


@pytest.mark.parametrize("code", sorted(RESERVED))
def test_a_reserved_code_fails(fresh: dict, code: str) -> None:
    with pytest.raises(ValueError, match="reserved for"):
        register(code, area={"0": "setup", "1": "setup", "2": "lifecycle"}[code[5]])
    assert not fresh


def test_the_reserved_codes_are_the_four_in_the_plan() -> None:
    assert dict(RESERVED) == {
        "BRG-E101": "M2",
        "BRG-W110": "M2",
        "BRG-W021": "M3",
        "BRG-E214": "M3",
    }


def test_each_area_takes_its_hundreds_digits(fresh: dict) -> None:
    register("BRG-E050", area="setup")
    register("BRG-E150", area="setup")
    register("BRG-E250", area="lifecycle")
    register("BRG-E350", area="change")
    register("BRG-E450", area="content")
    assert len(fresh) == 5


# The shipped rules.


LOADER_CODES = ("001", "002", "003", "004", "005", "100", "102", "103", "108", "112")
RECORD_CODES = ("006", "104", "111")


def test_the_shipped_rules_are_the_ten_loader_codes_and_the_three_record_rules() -> None:
    assert set(RULES) == {f"BRG-E{number}" for number in (*LOADER_CODES, *RECORD_CODES)}


def test_the_record_rules_have_checks_of_their_own_and_the_loader_rules_share_one() -> None:
    for number in RECORD_CODES:
        assert RULES[f"BRG-E{number}"].check is not registry.no_findings
        assert RULES[f"BRG-E{number}"].check.__module__.endswith("rules_records")
    loader_checks = {RULES[f"BRG-E{number}"].check for number in LOADER_CODES}
    assert len(loader_checks) == 1


def test_every_shipped_rule_is_complete_and_its_severity_matches_its_code() -> None:
    for code, shipped in RULES.items():
        assert shipped.code == code
        assert CODE_PATTERN.fullmatch(code)
        assert shipped.severity == ("error" if code[4] == "E" else "warning")
        assert shipped.fix.strip()
        assert shipped.title.strip()
        assert shipped.why.strip()
        assert shipped.passing
        assert shipped.failing
        assert code not in RESERVED


def test_every_code_the_loader_can_emit_is_a_registered_rule() -> None:
    pattern = re.compile(r"BRG-[EW][0-9]{3}")
    emitted: set[str] = set()
    for name in ("register.py", "registerfs.py", "yamlio/loader.py", "errors.py"):
        emitted |= set(pattern.findall((SRC / name).read_text(encoding="utf-8")))
    assert emitted
    assert emitted <= set(RULES)
