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
        ({"why": "First. Second."}, "more than one sentence"),
        ({"why": "First sentence.\nSecond line"}, "more than one sentence"),
        ({"why": "Is it? Yes."}, "more than one sentence"),
        ({"title": "Reserved for M2"}, "names a milestone"),
        ({"why": "Not before M3."}, "names a milestone"),
        ({"detail": "Planned for M1."}, "names a milestone"),
        ({"fix": "Wait for M4."}, "names a milestone"),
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


def test_a_variant_may_carry_its_own_fix_and_fix_for_falls_back_to_the_rules(fresh: dict) -> None:
    own = registry.Variant("Missing at {field}.", EXAMPLE, fix="Add it.")
    plain = registry.Variant("Wrong at {field}.", EXAMPLE)
    register(variants={"missing": own, "condition": plain})
    kept = fresh["BRG-E150"]
    assert kept.fix_for("missing") == "Add it."
    assert kept.fix_for("condition") == kept.fix
    assert kept.fix_for("") == kept.fix
    assert kept.fix_for("unknown") == kept.fix


@pytest.mark.parametrize(
    ("kind", "variant", "message"),
    [
        ("invalid", registry.Variant("w", EXAMPLE), "not a problem kind"),
        ("title\nforged", registry.Variant("w", EXAMPLE), "not a problem kind"),
        ("missing", registry.Variant("w", {}), "needs a failing example"),
        ("missing", registry.Variant("{unknown}", EXAMPLE), "can't fill"),
        ("missing", registry.Variant("{", EXAMPLE), "can't fill"),
        ("missing", registry.Variant("{0}", EXAMPLE), "can't fill"),
        ("missing", registry.Variant("w", EXAMPLE, fix=""), "empty Fix"),
        ("missing", registry.Variant("w", EXAMPLE, fix="  \n"), "empty Fix"),
        ("missing", registry.Variant("w", EXAMPLE, fix="Do it in M2."), "names a milestone"),
    ],
)
def test_a_bad_variant_fails_and_registers_nothing(
    fresh: dict, kind: str, variant: registry.Variant, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        register(variants={kind: variant})
    assert not fresh


def test_a_why_may_hold_a_file_name_a_token_and_one_trailing_stop(fresh: dict) -> None:
    register(why="The owning role at {field} isn't defined in roles.yaml.")
    register("BRG-E151", why="A value at {field} isn't v1.2 or roles.yaml")
    assert len(fresh) == 2


def test_detail_may_run_to_several_sentences_and_is_kept(fresh: dict) -> None:
    register(detail="One thing. Another thing.")
    assert fresh["BRG-E150"].detail == "One thing. Another thing."


def test_a_rule_without_detail_has_none(fresh: dict) -> None:
    register()
    assert fresh["BRG-E150"].detail == ""


@pytest.mark.parametrize(
    ("variant", "message"),
    [
        (registry.Variant("One. Two.", EXAMPLE), "more than one sentence"),
        (registry.Variant("Not before M2.", EXAMPLE), "names a milestone"),
    ],
)
def test_a_variant_sentence_is_one_sentence_and_names_no_milestone(
    fresh: dict, variant: registry.Variant, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        register(variants={"missing": variant})
    assert not fresh


def test_no_shipped_text_names_a_milestone_or_runs_to_two_sentences() -> None:
    for shipped in RULES.values():
        texts = [shipped.title, shipped.why, shipped.detail, shipped.fix]
        texts += [variant.why for variant in shipped.variants.values()]
        assert not any(registry.MILESTONE.search(text) for text in texts), shipped.code
        for text in (shipped.why, *(variant.why for variant in shipped.variants.values())):
            assert not registry.SENTENCE_BREAK.search(text.strip()), shipped.code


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
    """R38: `BRG-E` or `BRG-W` plus three digits, grouped by area."""
    register("BRG-E050", area="setup")
    register("BRG-E150", area="setup")
    register("BRG-E250", area="lifecycle")
    register("BRG-E350", area="change")
    register("BRG-E450", area="content")
    assert len(fresh) == 5


# The shipped rules.


LOADER_CODES = ("001", "002", "003", "004", "005", "100", "102", "103", "108", "112")
RECORD_CODES = ("006", "104", "111")
LIFECYCLE_CODES = ("200", "201")
LINK_CODES = (
    "BRG-E400",
    "BRG-E401",
    "BRG-E402",
    "BRG-E403",
    "BRG-E404",
    "BRG-E405",
    "BRG-W405",
    "BRG-W406",
    "BRG-W407",
)


TEXT_CODES = ("BRG-E410", "BRG-W411", "BRG-W420")
BASELINE_CODES = ("BRG-E105", "BRG-E106", "BRG-E310", "BRG-W301", "BRG-E301")
CONTENT_CODES = ("BRG-W120", "BRG-E202", "BRG-E109")


def test_the_shipped_rules_are_the_loader_record_lifecycle_link_text_and_baseline_codes() -> None:
    shipped = (*LOADER_CODES, *RECORD_CODES, *LIFECYCLE_CODES)
    expected = {f"BRG-E{number}" for number in shipped} | set(LINK_CODES) | set(TEXT_CODES)
    assert set(RULES) == expected | set(BASELINE_CODES) | set(CONTENT_CODES)


def test_the_link_rules_have_checks_of_their_own() -> None:
    for code in LINK_CODES:
        assert RULES[code].check is not registry.no_findings
        assert RULES[code].check.__module__.endswith("rules_links")


def test_the_text_rules_have_checks_of_their_own() -> None:
    for code in TEXT_CODES:
        assert RULES[code].check is not registry.no_findings
        assert RULES[code].check.__module__.endswith("rules_text")


def test_the_content_rules_have_checks_of_their_own() -> None:
    for code in CONTENT_CODES:
        assert RULES[code].check is not registry.no_findings
        assert RULES[code].check.__module__.endswith("rules_content")
        assert code not in registry.RESERVED


def test_the_lifecycle_rules_have_checks_of_their_own() -> None:
    for number in LIFECYCLE_CODES:
        assert RULES[f"BRG-E{number}"].check is not registry.no_findings
        assert RULES[f"BRG-E{number}"].check.__module__.endswith("rules_lifecycle")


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
