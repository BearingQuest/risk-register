import pytest

from bearing_register.core.ids import (
    ID_PATTERN,
    RESERVED_PREFIXES,
    RecordId,
    RecordType,
    format_id,
    next_id,
    parse_id,
    type_for_prefix,
)
from bearing_register.errors import InputError


def test_the_record_type_table_matches_the_prd() -> None:
    assert [(t.prefix, t.folder) for t in RecordType] == [
        ("R", "risks"),
        ("I", "issues"),
        ("F", "findings"),
        ("C", "controls"),
        ("A", "acceptances"),
    ]
    assert type_for_prefix("F") is RecordType.FINDING


def test_an_unknown_prefix_has_no_type() -> None:
    with pytest.raises(InputError):
        type_for_prefix("X")


@pytest.mark.parametrize(
    ("text", "prefix", "number"),
    [("R-0042", "R", 42), ("I-0001", "I", 1), ("A-9999", "A", 9999), ("R-10000", "R", 10000)],
)
def test_valid_ids_parse(text: str, prefix: str, number: int) -> None:
    assert parse_id(text) == RecordId(prefix, number)
    assert str(parse_id(text)) == text


@pytest.mark.parametrize(
    "text",
    [
        "R-00042",  # an extra leading zero
        "R-042",
        "R-42",
        "R-0000",  # matches the pattern, refused because IDs start at 1
        "R-00000",
        "AS-0001",  # assessments are reserved for v0.2
        "X-0001",
        "r-0042",
        "R0042",
        "R-0042-slug",
        "R-0042\n",
        " R-0042",
        "R-\u0660\u0660\u0664\u0662",  # Arabic-Indic digits
        "R-\uff10\uff10\uff14\uff12",  # full-width digits
        "",
    ],
)
def test_invalid_ids_are_refused(text: str) -> None:
    with pytest.raises(InputError):
        parse_id(text)


def test_r_0000_is_refused_by_the_zero_rule_not_the_pattern() -> None:
    assert ID_PATTERN.fullmatch("R-0000")
    with pytest.raises(InputError, match="start at 1"):
        parse_id("R-0000")


def test_reserved_prefixes_are_not_record_types() -> None:
    assert RESERVED_PREFIXES == ("AS",)
    assert all(prefix not in {t.prefix for t in RecordType} for prefix in RESERVED_PREFIXES)


@pytest.mark.parametrize(
    ("number", "expected"),
    [(1, "R-0001"), (42, "R-0042"), (9999, "R-9999"), (10000, "R-10000"), (123456, "R-123456")],
)
def test_format_id_pads_to_four_and_then_grows(number: int, expected: str) -> None:
    assert format_id("R", number) == expected


@pytest.mark.parametrize(("prefix", "number"), [("R", 0), ("R", -1), ("X", 1), ("AS", 1)])
def test_format_id_refuses_what_it_can_not_mint(prefix: str, number: int) -> None:
    with pytest.raises(InputError):
        format_id(prefix, number)


def test_ids_compare_by_prefix_and_number_not_as_text() -> None:
    assert parse_id("R-9999") < parse_id("R-10000")
    assert "R-9999" > "R-10000"  # as text the order is the other way round
    assert sorted(parse_id(t) for t in ["R-10000", "I-0002", "R-0009"]) == [
        parse_id("I-0002"),
        parse_id("R-0009"),
        parse_id("R-10000"),
    ]


def test_next_id_starts_at_one() -> None:
    assert next_id("R", []) == "R-0001"


def test_next_id_is_the_highest_of_the_prefix_plus_one_even_with_gaps() -> None:
    assert next_id("R", ["R-0001", "R-0007", "R-0003"]) == "R-0008"


def test_next_id_ignores_other_prefixes_and_invalid_entries() -> None:
    existing = ["I-0500", "R-0002", "R-00099", "R-0000", "junk", "AS-0900", "R-0002\n"]
    assert next_id("R", existing) == "R-0003"


def test_next_id_compares_numbers_not_text() -> None:
    assert next_id("R", ["R-9999", "R-10000"]) == "R-10001"
    assert next_id("R", {"R-10000", "R-9999"}) == "R-10001"
