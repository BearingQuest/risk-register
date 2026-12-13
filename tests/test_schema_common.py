import dataclasses
from datetime import date
from decimal import Decimal
from typing import Annotated

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from bearing_register.core.ids import RecordId
from bearing_register.schema.common import (
    MAX_ITEMS,
    MAX_TEXT,
    MAX_TITLE,
    AcceptanceRef,
    AnyRef,
    Bool,
    ControlRef,
    CsfId,
    DecimalText,
    FindingRef,
    IsoDate,
    IssueRef,
    Items,
    Level,
    LevelField,
    LinkText,
    PlainStr,
    RecordIdField,
    RecordModel,
    RiskRef,
    Role,
    Sha256,
    Tag,
    Text,
    TierField,
    Title,
    TypeInfo,
    enum_parser,
    int_parser,
    plain_tree,
)
from bearing_register.yamlio.loader import load_mapping

CANARY = "hunter2-do-not-echo"


def check(annotation: object, value: object) -> object:
    return TypeAdapter(annotation).validate_python(value)


def error_type(annotation: object, value: object) -> str:
    with pytest.raises(ValidationError) as caught:
        TypeAdapter(annotation).validate_python(value)
    (error,) = caught.value.errors()
    assert CANARY not in str(error["msg"])
    return error["type"]


# -- the strict-mode spike, pinned -----------------------------------------------------


class _Inner(RecordModel):
    flag: Bool
    when: IsoDate


class _Outer(RecordModel):
    inner: _Inner | None = None
    items: Items[_Inner] = ()


def test_strict_models_take_nested_dicts_and_tuples_but_not_lists() -> None:
    row = {"flag": "true", "when": "2026-12-04"}
    outer = _Outer.model_validate({"inner": row, "items": (row, row)})
    assert outer.inner is not None
    assert outer.inner.flag is True
    assert outer.inner.when == date(2026, 12, 4)
    assert len(outer.items) == 2
    with pytest.raises(ValidationError):
        _Outer.model_validate({"items": [row]})


def test_a_record_model_refuses_unknown_fields_and_edits() -> None:
    with pytest.raises(ValidationError) as caught:
        _Inner.model_validate({"flag": "true", "when": "2026-12-04", "extra": "x"})
    assert caught.value.errors()[0]["type"] == "extra_forbidden"
    inner = _Inner.model_validate({"flag": "true", "when": "2026-12-04"})
    with pytest.raises(ValidationError):
        inner.flag = False  # type: ignore[misc]


def test_a_model_refuses_native_values_because_everything_arrives_as_text() -> None:
    with pytest.raises(ValidationError) as caught:
        _Inner(flag=True, when=date(2026, 12, 4))  # type: ignore[arg-type]
    assert {error["type"] for error in caught.value.errors()} == {"not_text"}


def test_a_list_of_more_than_100_entries_is_refused() -> None:
    row = {"flag": "true", "when": "2026-12-04"}
    assert MAX_ITEMS == 100
    assert len(_Outer.model_validate({"items": (row,) * 100}).items) == 100
    with pytest.raises(ValidationError) as caught:
        _Outer.model_validate({"items": (row,) * 101})
    assert caught.value.errors()[0]["type"] == "too_long"


# -- bool, int, date ---------------------------------------------------------------------


def test_bool_accepts_only_true_and_false() -> None:
    assert check(Bool, "true") is True
    assert check(Bool, "false") is False
    for bad in ("no", "yes", "NO", "on", "off", "True", "FALSE", "1", "0", "", " true"):
        assert error_type(Bool, bad) == "bad_bool"


def test_bool_refuses_a_real_bool_or_number_because_values_arrive_as_text() -> None:
    for bad in (True, False, 1, 0, None):
        assert error_type(Bool, bad) == "not_text"


def test_int_parser_accepts_a_whole_number_without_leading_zeros_in_range() -> None:
    annotation = Annotated[int, int_parser(1, 120)]
    assert check(annotation, "12") == 12
    assert check(annotation, "120") == 120
    for bad in ("0042", "+5", "1e3", "12.0", "-1", " 12", "", "\u0661\u0662"):
        assert error_type(annotation, bad) == "bad_int"
    assert error_type(annotation, "0") == "int_range"
    assert error_type(annotation, "121") == "int_range"
    assert check(Annotated[int, int_parser(0, 5)], "0") == 0


def test_iso_date_accepts_a_real_calendar_date_in_one_form() -> None:
    assert check(IsoDate, "2026-12-04") == date(2026, 12, 4)
    assert check(IsoDate, "2028-02-29") == date(2028, 2, 29)


@pytest.mark.parametrize(
    "bad",
    [
        "04/12/2026",
        "12/04/2026",
        "2026/12/04",
        "2026-2-3",
        "2026-12-4",
        "20261204",
        "2026-02-30",
        "2027-02-29",
        "2026-13-01",
        "2026-12-04T00:00:00",
        "2026-12-04\n",
        " 2026-12-04",
        "\u0662\u0660\u0662\u0666-\u0661\u0662-\u0660\u0664",
        "",
    ],
)
def test_iso_date_refuses_every_other_form(bad: str) -> None:
    assert error_type(IsoDate, bad) == "bad_date"


# -- enums ---------------------------------------------------------------------------------


def test_level_and_tier_accept_exact_lowercase_words() -> None:
    assert check(LevelField, "very_high") is Level.VERY_HIGH
    assert check(TierField, "critical").value == "critical"
    for bad in ("High", "very high", "veryhigh", "medium", "", "high "):
        assert error_type(LevelField, bad) == "bad_choice"
    assert error_type(TierField, "very_high") == "bad_choice"


def test_enum_parser_message_lists_the_choices_and_not_the_input() -> None:
    with pytest.raises(ValidationError) as caught:
        TypeAdapter(Annotated[Level, enum_parser(Level)]).validate_python(CANARY)
    message = str(caught.value.errors()[0]["msg"])
    assert "very_low, low, moderate, high, very_high" in message
    assert CANARY not in message


# -- ids and refs --------------------------------------------------------------------------


def test_record_id_parses_text_into_a_record_id() -> None:
    assert check(RecordIdField, "R-0042") == RecordId("R", 42)
    assert check(RecordIdField, "R-10000") == RecordId("R", 10000)
    for bad in ("R-00042", "R-042", "R-0000", "X-0001", "AS-0001", "r-0001", "R-0001\n", ""):
        assert error_type(RecordIdField, bad) == "bad_id"


@pytest.mark.parametrize(
    ("alias", "good", "wrong"),
    [
        (RiskRef, "R-0001", "I-0001"),
        (IssueRef, "I-0001", "R-0001"),
        (FindingRef, "F-0001", "C-0001"),
        (ControlRef, "C-0001", "A-0001"),
        (AcceptanceRef, "A-0001", "F-0001"),
    ],
)
def test_a_ref_accepts_only_its_own_record_type(alias: object, good: str, wrong: str) -> None:
    assert str(check(alias, good)) == good
    assert error_type(alias, wrong) == "wrong_ref_type"
    assert error_type(alias, "R-00001") == "bad_id"


def test_any_ref_accepts_each_of_the_five_prefixes() -> None:
    for text in ("R-0001", "I-0001", "F-0001", "C-0001", "A-0001"):
        assert str(check(AnyRef, text)) == text
    assert error_type(AnyRef, "AS-0001") == "bad_id"


# -- text, sha, url, role, csf, tag ------------------------------------------------------


def test_text_and_title_bounds() -> None:
    assert (MAX_TEXT, MAX_TITLE) == (4000, 200)
    assert check(Text, "a" * 4000) == "a" * 4000
    assert error_type(Text, "a" * 4001) == "too_long"
    assert check(Title, "a" * 200) == "a" * 200
    assert error_type(Title, "a" * 201) == "too_long"
    assert error_type(Text, "") == "too_short"
    assert error_type(Title, PlainStr("a" * 201)) == "too_long"


def test_text_refuses_a_non_string() -> None:
    for bad in (5, True, None, ["a"], {"a": "b"}):
        assert error_type(Text, bad) == "not_text"


def test_a_quoted_scalar_that_looks_like_a_bool_or_number_is_text() -> None:
    for word in ("no", "yes", "on", "0042", "1e3", "2026-12-04", "null", "~", "y", "n"):
        assert check(Title, word) == word


def test_an_unquoted_scalar_that_another_yaml_tool_would_retype_is_refused() -> None:
    for word in (
        "no",
        "yes",
        "on",
        "NO",
        "0042",
        "1e3",
        "2026-12-04",
        "null",
        "~",
        "y",
        "",
        "0o17",
    ):
        assert error_type(Title, PlainStr(word)) == "ambiguous_plain"
        assert error_type(Text, PlainStr(word)) == "ambiguous_plain"
    assert check(Title, PlainStr("Attacker signs in")) == "Attacker signs in"
    assert type(check(Title, PlainStr("Attacker signs in"))) is str


def test_sha256_is_64_lowercase_hex() -> None:
    good = "ab" * 32
    assert check(Sha256, good) == good
    for bad in (good.upper(), good[:-1], good + "0", "g" * 64, "", good + "\n"):
        assert error_type(Sha256, bad) == "bad_sha256"


def test_a_link_is_bounded_text_without_spaces_and_the_link_rules_judge_the_rest() -> None:
    good = [
        "https://example.org/a?b=1#c",
        # what the link rules (E400-E404) judge: the schema lets each of these through
        "http://example.org",
        "javascript:alert(1)",
        "data:text/html,hello",
        "file:///etc/passwd",
        "https://user:pass@example.org",
        "https://127.0.0.1/",
        "HTTPS://EXAMPLE.ORG",
        "example.org/x",
        "https://[::1",
    ]
    for text in good:
        assert check(LinkText, text) == text
    bad = [
        "https://exa mple.org",
        "https://example.org/\n",
        "https://example.org/\t",
        "https://example.org/\x00",
        "",
        "https://example.org/" + "a" * 2048,
    ]
    for text in bad:
        assert error_type(LinkText, text) == "bad_url", text
    assert len(check(LinkText, "https://e.org/" + "a" * (2048 - 14))) == 2048


def test_role_is_a_slug_up_to_64_characters() -> None:
    assert check(Role, "platform-engineering") == "platform-engineering"
    assert check(Role, "a" * 64) == "a" * 64
    for bad in ("a" * 65, "Security", "two words", "-lead", "lead-", "a--b", "", "../x"):
        assert error_type(Role, bad) == "bad_role"


def test_csf_id_is_one_of_the_22_category_ids() -> None:
    assert check(CsfId, "GV.RM") == "GV.RM"
    for bad in ("GV.XX", "gv.rm", "GV", "GV.RM.01", "GV.RM ", "PR.AC", ""):
        assert error_type(CsfId, bad) == "bad_csf_id"


def test_tag_accepts_attack_and_owasp_ids_by_pattern() -> None:
    for good in ("T1566", "T1566.001", "A01:2021"):
        assert check(Tag, good) == good
    for bad in ("T1234x", "xT1234", "T1234.12", "A1:2021", "A01:21", "phishing", "", "T1234\n"):
        assert error_type(Tag, bad) == "bad_tag"


def test_every_type_carries_info_for_the_field_reference() -> None:
    for alias in (
        Text,
        Title,
        Bool,
        IsoDate,
        DecimalText,
        Sha256,
        LinkText,
        Role,
        CsfId,
        Tag,
        RiskRef,
        AnyRef,
    ):
        infos = [m for m in alias.__metadata__ if isinstance(m, TypeInfo)]  # type: ignore[attr-defined]
        assert len(infos) == 1
        assert infos[0].name
        assert dataclasses.is_dataclass(infos[0])


# -- plain_tree ------------------------------------------------------------------------------


def test_plain_tree_marks_unquoted_scalars_and_turns_lists_into_tuples() -> None:
    tree = plain_tree(load_mapping(b'a: no\nb: "no"\nc: |\n  no\nd:\n  - x\n  - "y"\ne:\n  f: z\n'))
    assert isinstance(tree, dict)
    assert isinstance(tree["a"], PlainStr)
    assert type(tree["b"]) is str
    assert type(tree["c"]) is str
    assert tree["d"] == ("x", "y")
    assert isinstance(tree["d"][0], PlainStr)
    assert type(tree["d"][1]) is str
    assert isinstance(tree["e"], dict)
    assert isinstance(tree["e"]["f"], PlainStr)


def test_a_model_fed_from_plain_tree_refuses_an_unquoted_ambiguous_title() -> None:
    class Holder(RecordModel):
        title: Title

    assert Holder.model_validate(plain_tree(load_mapping(b'title: "no"\n'))).title == "no"
    with pytest.raises(ValidationError) as caught:
        Holder.model_validate(plain_tree(load_mapping(b"title: no\n")))
    assert caught.value.errors()[0]["type"] == "ambiguous_plain"


def test_base_model_is_pydantic() -> None:
    assert issubclass(RecordModel, BaseModel)


# -- role and sha256 refuse an unquoted value another YAML tool would retype (R7) -----------------


def test_role_and_sha256_refuse_an_unquoted_ambiguous_value() -> None:
    for word in ("no", "yes", "null", "off", "y", "n", "1e3", "2026-12-04", ""):
        assert error_type(Role, PlainStr(word)) == "ambiguous_plain", word
    digits = "1" * 64
    assert error_type(Sha256, PlainStr(digits)) == "ambiguous_plain"
    assert check(Role, PlainStr("security")) == "security"
    assert check(Sha256, PlainStr("ab" * 32)) == "ab" * 32


def test_role_and_sha256_accept_the_same_words_when_quoted() -> None:
    assert check(Role, "no") == "no"
    assert check(Role, "null") == "null"
    assert check(Sha256, "1" * 64) == "1" * 64


# -- DecimalText -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "good",
    [
        "0",
        "0.5",
        "1500000",
        "10",
        "0.000001",
        "999999999999999",
        "999999999999999.999999",
        "123456789012345.123456",
        "0.0",
    ],
)
def test_decimal_text_accepts_plain_and_quoted_numbers_exactly(good: str) -> None:
    expected = Decimal(good)
    for value in (good, PlainStr(good)):
        parsed = check(DecimalText, value)
        assert type(parsed) is Decimal
        assert parsed == expected
        assert str(parsed) == str(expected)


def test_decimal_text_does_not_drift_like_a_float() -> None:
    parsed = check(DecimalText, "0.1")
    assert type(parsed) is Decimal
    assert parsed + check(DecimalText, "0.2") == Decimal("0.3")
    assert check(DecimalText, "123456789012345.123456") == Decimal("123456789012345.123456")


@pytest.mark.parametrize(
    "bad",
    [
        "-1",
        "+1",
        "1e6",
        "1E6",
        "NaN",
        "Infinity",
        "inf",
        "1,000",
        "1_000",
        "01",
        "00",
        ".5",
        "5.",
        " 5",
        "5 ",
        "5\n",
        "",
        "1.2.3",
        "0x10",
        "1" * 16,
        "0." + "1" * 7,
        "1" * 16 + ".5",
        "\u0665",
        "١٢",
    ],
)
def test_decimal_text_refuses_everything_else_with_one_message(bad: str) -> None:
    with pytest.raises(ValidationError) as caught:
        TypeAdapter(DecimalText).validate_python(bad)
    (error,) = caught.value.errors()
    assert error["type"] == "bad_decimal"
    with pytest.raises(ValidationError) as canary:
        TypeAdapter(DecimalText).validate_python(CANARY)
    assert error["msg"] == canary.value.errors()[0]["msg"]
    assert CANARY not in error["msg"]


def test_decimal_text_refuses_a_non_string_and_never_echoes_the_value() -> None:
    for bad in (5, 5.0, Decimal("5"), None, True):
        assert error_type(DecimalText, bad) == "not_text"
    assert error_type(DecimalText, CANARY) == "bad_decimal"


def test_decimal_text_limits_are_the_boundary() -> None:
    assert check(DecimalText, "9" * 15) == Decimal("9" * 15)
    assert error_type(DecimalText, "9" * 16) == "bad_decimal"
    assert check(DecimalText, "0." + "9" * 6) == Decimal("0." + "9" * 6)
    assert error_type(DecimalText, "0." + "9" * 7) == "bad_decimal"
