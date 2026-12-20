"""The canonical writer: one form, every value type, the E410 refusal and the round trip.

The property that matters: for every record type and config file, `emit(model)` loaded and
validated through `register.parse_file` (the path `load_register` uses) gives an equal model, and
emitting that gives identical bytes.
"""

import inspect
from decimal import Decimal
from enum import StrEnum
from pathlib import Path

import pytest
from _canary import never_shown
from _records import CANARY, MODELS, fixture_text, reload, tree
from _text import UNSAFE_CODE_POINTS
from pydantic import BaseModel

from bearing_register.core.ids import RecordType
from bearing_register.core.text_safety import has_unsafe
from bearing_register.errors import EmitError
from bearing_register.schema import acceptance, config, control, finding, issue, risk
from bearing_register.schema.common import Tier
from bearing_register.schema.config import (
    AppetiteConfig,
    BearingConfig,
    RolesConfig,
    adopter_category_ids,
)
from bearing_register.schema.risk import ALLOW_COMPUTED, FairRange, Risk
from bearing_register.schema.taxonomy import CATEGORY_IDS
from bearing_register.yamlio.emitter import NEVER_WRITTEN, Emitted, double_quoted, emit
from bearing_register.yamlio.loader import MAX_BYTES, Scalar, is_ambiguous_plain, load_mapping

CONFIG = Path(__file__).parent / "fixtures" / "config"
KINDS = ("minimal", "full")
CONFIG_MODELS = {
    "bearing.yaml": BearingConfig,
    "roles.yaml": RolesConfig,
    "appetite.yaml": AppetiteConfig,
}
LINE_SEPARATOR = "\N{LINE SEPARATOR}"
PARAGRAPH_SEPARATOR = "\N{PARAGRAPH SEPARATOR}"
NEXT_LINE = "\x85"

# What a free-text field may hold that is awkward in YAML. Each is valid text for a title.
HOSTILE = [
    ":",
    ",",
    "#",
    "---",
    "...",
    "a\nb",
    "a\tb",
    "a\rb",
    "&a",
    "*a",
    "!tag",
    " leading",
    "trailing ",
    "  both  ",
    "'single'",
    '"double"',
    "back\\slash",
    "ends with a backslash\\",
    "no",
    "null",
    "0123",
    "1e3",
    "key: value",
    "- item",
    "[a, b]",
    "{a: b}",
    "% directive",
    "@at",
    "`tick`",
    "| pipe",
    "> fold",
    "? question",
    "text # not a comment",
    "x" * 200,
    "caf\u00e9 \u65e5\u672c\u8a9e \U0001f600",
]

TEXT_FIELDS = [
    (RecordType.RISK, "title"),
    (RecordType.RISK, "what_could_happen"),
    (RecordType.ISSUE, "title"),
    (RecordType.ISSUE, "what_happened"),
    (RecordType.FINDING, "title"),
    (RecordType.FINDING, "what_was_found"),
    (RecordType.CONTROL, "title"),
    (RecordType.CONTROL, "what_it_does"),
    (RecordType.ACCEPTANCE, "rationale"),
]


def load_record(record_type: RecordType, kind: str = "minimal") -> BaseModel:
    return reload(MODELS[record_type], fixture_text(kind, record_type).encode())


def round_trip(model: BaseModel, model_type: type[BaseModel], context: dict | None = None) -> bytes:
    """Emit, reload through the register's path, check it equal and byte-stable; give the bytes."""
    data = emit(model).content
    again = reload(model_type, data, context)
    assert again == model
    assert emit(again).content == data
    return data


# -- the property, over both fixture sets ---------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("record_type", list(RecordType))
def test_every_record_fixture_round_trips_to_an_equal_model_and_identical_bytes(
    kind: str, record_type: RecordType
) -> None:
    round_trip(load_record(record_type, kind), MODELS[record_type])


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("name", list(CONFIG_MODELS))
def test_every_config_fixture_round_trips_to_an_equal_model_and_identical_bytes(
    kind: str, name: str
) -> None:
    bearing = reload(BearingConfig, (CONFIG / kind / "bearing.yaml").read_bytes())
    context = {CATEGORY_IDS: adopter_category_ids(bearing)}
    model = reload(CONFIG_MODELS[name], (CONFIG / kind / name).read_bytes(), context)
    round_trip(model, CONFIG_MODELS[name], context)


def test_the_full_fixtures_use_every_nesting_shape_so_the_property_is_not_trivial() -> None:
    data = emit(load_record(RecordType.RISK, "full")).content.decode()
    assert "\n      milestones:\n        - description:" in data  # list in list item in mapping
    assert "\n    fair:\n      frequency_per_year:\n        minimum:" in data  # nested models
    assert "\ntriggers:\n  - " in data  # list of text


# -- the exact bytes, written by hand -------------------------------------------------------------

MINIMAL_RISK = (
    b"id: R-0001\n"
    b"type: threat\n"
    b"status: identified\n"
    b'title: "Attacker signs in with a stolen password"\n'
    b'what_could_happen: "Because staff reuse passwords, an attacker could sign in to the admin '
    b'console, so customer data could be exposed."\n'
    b'owner: "security"\n'
    b"likelihood: moderate\n"
    b"impact: high\n"
    b"horizon_months: 12\n"
    b"created: 2026-12-02\n"
)


def test_the_minimal_risk_emits_the_bytes_written_by_hand() -> None:
    assert emit(load_record(RecordType.RISK)).content == MINIMAL_RISK


SHAPES_IN = """vendor_dependency: false
related: []
id: R-0042
type: threat
status: assessing
title: Attacker signs in with a stolen password
what_could_happen: "Because staff reuse passwords, an attacker could sign in."
owner: security
likelihood: moderate
impact: high
horizon_months: 12
created: 2026-12-02
triggers: [ "A leak", "Two failed sign-ins" ]
assessment:
  inherent:
    likelihood: high
    fair:
      frequency_per_year:
        minimum: 0.10
        maximum: 2
treatment:
  actions:
    - description: "Roll out the password manager."
      owner: it-operations
      milestones:
        - description: "Pilot."
          due_on: 2026-12-20
        - description: "Rollout."
          due_on: 2027-02-28
          completed_on: 2027-02-27
evidence:
  - url: https://example.com/a
    collected_on: 2026-12-01
"""

SHAPES_OUT = b"""id: R-0042
type: threat
status: assessing
title: "Attacker signs in with a stolen password"
what_could_happen: "Because staff reuse passwords, an attacker could sign in."
owner: "security"
likelihood: moderate
impact: high
horizon_months: 12
created: 2026-12-02
assessment:
  inherent:
    likelihood: high
    fair:
      frequency_per_year:
        minimum: 0.10
        maximum: 2
treatment:
  actions:
    - description: "Roll out the password manager."
      owner: "it-operations"
      milestones:
        - description: "Pilot."
          due_on: 2026-12-20
        - description: "Rollout."
          due_on: 2027-02-28
          completed_on: 2027-02-27
related: []
triggers:
  - "A leak"
  - "Two failed sign-ins"
evidence:
  - url: "https://example.com/a"
    collected_on: 2026-12-01
vendor_dependency: false
"""


def test_every_nesting_shape_is_written_as_laid_out_by_hand_in_the_models_field_order() -> None:
    model = reload(Risk, SHAPES_IN.encode())
    assert emit(model).content == SHAPES_OUT


def test_the_output_has_no_bom_no_carriage_return_and_one_final_newline() -> None:
    data = emit(load_record(RecordType.RISK, "full")).content
    assert not data.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in data
    assert data.endswith(b"\n") and not data.endswith(b"\n\n")


def test_unset_optional_fields_are_left_out() -> None:
    data = emit(load_record(RecordType.RISK)).content.decode()
    assert set(line.split(":")[0] for line in data.splitlines()) == {
        "id",
        "type",
        "status",
        "title",
        "what_could_happen",
        "owner",
        "likelihood",
        "impact",
        "horizon_months",
        "created",
    }


# -- every value type -----------------------------------------------------------------------------


def all_enums() -> list[type[StrEnum]]:
    found: list[type[StrEnum]] = []
    for module in (risk, issue, finding, control, acceptance, config):
        found += [
            value
            for _, value in inspect.getmembers(module, inspect.isclass)
            if issubclass(value, StrEnum) and value is not StrEnum
        ]
    return [*dict.fromkeys([*found, Tier])]


def test_every_enum_word_is_a_safe_identifier_so_it_is_written_plain() -> None:
    members = [member for enum in all_enums() for member in enum]
    assert len(members) > 30
    for member in members:
        assert member.value.replace("_", "").isalpha(), member
        assert not is_ambiguous_plain(member.value), member


def test_bool_is_written_before_int_and_enums_before_text() -> None:
    model = reload(Risk, SHAPES_IN.encode().replace(b"false", b"true"))
    lines = emit(model).content.decode().splitlines()
    assert "vendor_dependency: true" in lines
    assert "type: threat" in lines  # an enum is a str too, but is not quoted
    assert "horizon_months: 12" in lines


def test_a_decimal_keeps_its_digits_and_never_takes_an_exponent() -> None:
    def written(value: Decimal) -> str:
        data = emit(FairRange.model_construct(minimum=value)).content.decode()
        assert data.startswith("minimum: ")
        return data.removeprefix("minimum: ").strip()

    assert written(Decimal("1.50")) == "1.50"
    assert written(Decimal("0.10")) == "0.10"
    assert written(Decimal("1E+3")) == "1000"
    assert written(Decimal("1.5E+2")) == "150"
    assert written(Decimal("123456789012345.123456")) == "123456789012345.123456"


@pytest.mark.parametrize("zero", ["-0", "-0.00", "0", "0.00"])
def test_negative_zero_is_written_as_zero_and_loads_back_equal_with_identical_bytes(
    zero: str,
) -> None:
    model = FairRange.model_construct(minimum=Decimal(zero))
    data = round_trip_range(model)
    assert data == f"minimum: {zero.removeprefix('-')}\n".encode()


def round_trip_range(model: FairRange) -> bytes:
    data = emit(model).content
    again = reload(FairRange, data)
    assert again.minimum == model.minimum  # -0 == 0
    assert emit(again).content == data
    return data


# The value is the shape under test (a sign, NaN, an exponent), so it can't carry a canary: the
# whole fixed message is asserted instead, which no echo of the value could equal.
@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("NaN", "a number must be a finite number"),
        ("sNaN", "a number must be a finite number"),
        ("Infinity", "a number must be a finite number"),
        ("-Infinity", "a number must be a finite number"),
        ("-1", "a number can't be negative"),
        ("-0.5", "a number can't be negative"),
        ("-1E-7", "a number can't be negative"),
    ],
)
def test_a_decimal_the_loader_would_refuse_is_refused_without_naming_it(
    value: str, message: str
) -> None:
    with pytest.raises(EmitError) as caught:
        emit(FairRange.model_construct(minimum=Decimal(value)))
    assert str(caught.value) == f"minimum: {message}"
    assert caught.value.path == "minimum"


def test_an_empty_list_and_an_empty_model_are_written_so_they_load_back() -> None:
    text = MINIMAL_RISK + b"assessment:\n  inherent: {}\nrelated: []\n"
    model = reload(Risk, text)
    assert model.related == ()
    data = round_trip(model, Risk)
    assert b"assessment:\n  inherent: {}\n" in data
    assert b"related: []\n" in data


def test_an_empty_mapping_of_categories_loads_back_equal() -> None:
    model = reload(
        AppetiteConfig,
        (CONFIG / "minimal" / "appetite.yaml").read_bytes() + b"categories: {}\n",
    )
    assert model.categories == {}
    assert b"categories: {}\n" in round_trip(model, AppetiteConfig)


class Row(BaseModel):
    a: str | None = None
    b: dict[str, str] | None = None


class Holder(BaseModel):
    rows: tuple[Row, ...]
    dicts: tuple[dict[str, str], ...]
    extra: dict[str, str]
    nothing: Row


def test_models_and_mappings_inside_lists_and_empty_ones_are_written_by_the_same_rules() -> None:
    holder = Holder(
        rows=(Row(), Row(a="x", b={"k": "v"})),
        dicts=({}, {"yes": "v", "k2": "w"}),
        extra={"no": "v"},
        nothing=Row(),
    )
    assert emit(holder).content == (
        b'rows:\n  - {}\n  - a: "x"\n    b:\n      k: "v"\n'
        b'dicts:\n  - {}\n  - "yes": "v"\n    k2: "w"\n'
        b'extra:\n  "no": "v"\nnothing: {}\n'
    )


def test_a_value_of_a_kind_brg_does_not_write_is_refused() -> None:
    class Odd(BaseModel):
        x: float

    with pytest.raises(EmitError) as caught:
        emit(Odd(x=1.5))
    assert caught.value.path == "x"


# -- text: quoting, the three line breaks, hostile strings -----------------------------------------


@pytest.mark.parametrize("text", [*HOSTILE, "", LINE_SEPARATOR, PARAGRAPH_SEPARATOR, NEXT_LINE])
def test_double_quoted_text_loads_back_exactly(text: str) -> None:
    root = load_mapping(f"k: {double_quoted(text)}\n".encode())
    value = root.entries["k"]
    assert isinstance(value, Scalar)
    assert value.style == "quoted"
    assert value.text == text
    assert "\n" not in double_quoted(text)


@pytest.mark.parametrize(
    ("char", "escape", "raw"),
    [
        (LINE_SEPARATOR, "\\u2028", b"\xe2\x80\xa8"),
        (PARAGRAPH_SEPARATOR, "\\u2029", b"\xe2\x80\xa9"),
        (NEXT_LINE, "\\x85", b"\xc2\x85"),
    ],
)
def test_the_three_yaml_line_breaks_are_written_as_ascii_escapes(
    char: str, escape: str, raw: bytes
) -> None:
    written = double_quoted(f"a{char}b").encode("utf-8")
    assert written == b'"a' + escape.encode("ascii") + b'b"'
    assert raw not in written


@pytest.mark.parametrize(("record_type", "field"), TEXT_FIELDS)
@pytest.mark.parametrize("text", HOSTILE)
def test_a_hostile_string_survives_every_free_text_field(
    record_type: RecordType, field: str, text: str
) -> None:
    changed = load_record(record_type).model_copy(update={field: text})
    data = round_trip(changed, MODELS[record_type])
    assert f"{field}: ".encode() in data


@pytest.mark.parametrize(("record_type", "field"), [(RecordType.RISK, "what_could_happen")])
def test_the_longest_text_survives(record_type: RecordType, field: str) -> None:
    changed = load_record(record_type).model_copy(update={field: "y" * 4000})
    round_trip(changed, MODELS[record_type])


@pytest.mark.parametrize("text", HOSTILE)
def test_a_hostile_string_survives_config_free_text(text: str) -> None:
    appetite = reload(
        AppetiteConfig,
        (CONFIG / "full" / "appetite.yaml").read_bytes(),
        {CATEGORY_IDS: frozenset({"physical-security"})},
    )
    changed = appetite.model_copy(
        update={"default": appetite.default.model_copy(update={"objective": text})}
    )
    round_trip(changed, AppetiteConfig, {CATEGORY_IDS: frozenset({"physical-security"})})

    bearing = reload(BearingConfig, (CONFIG / "full" / "bearing.yaml").read_bytes())
    assert bearing.categories is not None and bearing.categories.add
    added = bearing.categories.add[0].model_copy(update={"covers": text})
    categories = bearing.categories.model_copy(update={"add": (added,)})
    round_trip(bearing.model_copy(update={"categories": categories}), BearingConfig)


# -- keys ------------------------------------------------------------------------------------------

AMBIGUOUS_ROLES = ["no", "on", "off", "yes", "y", "n", "null", "true", "false"]


def roles_config(*names: str) -> RolesConfig:
    return RolesConfig.model_validate(
        {
            "roles": {name: {"members": ("alice-dev",)} for name in names},
            "approvals": {tier: ("owning-role",) for tier in ("low", "medium", "high", "critical")},
            "governance": names[0],
        }
    )


@pytest.mark.parametrize("name", AMBIGUOUS_ROLES)
def test_a_role_key_another_yaml_tool_would_misread_is_quoted_and_loads_without_e003(
    name: str,
) -> None:
    data = round_trip(roles_config(name, "security"), RolesConfig).decode()
    assert f'\n  "{name}":\n' in data
    assert "\n  security:\n" in data


def test_a_safe_key_is_written_plain() -> None:
    data = emit(load_record(RecordType.RISK)).content.decode()
    assert data.startswith("id: ")
    assert '"id"' not in data


def test_keys_that_are_not_identifiers_are_quoted() -> None:
    assert emit(
        Holder(rows=(), dicts=(), extra={"a b": "v", "7up": "v"}, nothing=Row())
    ).content == (b'rows: []\ndicts: []\nextra:\n  "a b": "v"\n  "7up": "v"\nnothing: {}\n')


# -- the E410 refusal ------------------------------------------------------------------------------


@pytest.mark.parametrize("code", UNSAFE_CODE_POINTS)
def test_every_character_e410_flags_is_refused_in_a_value_without_naming_it(code: int) -> None:
    char = chr(code)
    assert has_unsafe(char)
    changed = load_record(RecordType.RISK).model_copy(update={"title": f"{CANARY}{char}"})
    with pytest.raises(EmitError) as caught:
        emit(changed)
    message = str(caught.value)
    assert caught.value.path == "title"
    never_shown(CANARY, message)
    # The character is the shape under test and can't carry a canary: the whole fixed message is
    # asserted, which no echo of it could equal.
    assert message == "title: this holds a hidden or control character brg won't write"


@pytest.mark.parametrize("char", [LINE_SEPARATOR, PARAGRAPH_SEPARATOR, NEXT_LINE])
def test_the_three_line_breaks_are_refused_by_emit_as_well_as_escaped_by_the_quoting(
    char: str,
) -> None:
    changed = load_record(RecordType.ISSUE).model_copy(update={"what_happened": f"a{char}b"})
    with pytest.raises(EmitError):
        emit(changed)


def test_a_tab_and_a_newline_are_not_refused() -> None:
    changed = load_record(RecordType.RISK).model_copy(update={"title": "a\tb\nc"})
    assert b'title: "a\\tb\\nc"\n' in emit(changed).content


def test_a_refused_key_is_named_as_a_key_and_never_shown() -> None:
    roles = roles_config("security")
    bad = f"{CANARY}{chr(0x200B)}"
    changed = roles.model_copy(update={"roles": {bad: roles.roles["security"]}})
    with pytest.raises(EmitError) as caught:
        emit(changed)
    assert caught.value.path == "roles.<key>"
    assert CANARY not in str(caught.value)


def test_a_refused_list_entry_is_named_by_its_place() -> None:
    changed = load_record(RecordType.RISK).model_copy(
        update={"triggers": ("fine", f"bad{chr(0x202E)}")}
    )
    with pytest.raises(EmitError) as caught:
        emit(changed)
    assert caught.value.path == "triggers[1]"


# -- computed: and the size limit ------------------------------------------------------------------


def test_computed_is_never_written() -> None:
    assert {"computed"} == NEVER_WRITTEN
    assert b"computed" not in emit(load_record(RecordType.RISK, "full")).content


def test_a_set_computed_block_is_refused_and_not_written() -> None:
    text = fixture_text("minimal", RecordType.RISK) + "computed:\n  tier: high\n"
    model = Risk.model_validate(tree(text), context={ALLOW_COMPUTED: True})
    assert model.computed is not None
    with pytest.raises(EmitError) as caught:
        emit(model)
    assert caught.value.path == "computed"


def sized(total: int) -> Risk:
    """A valid risk whose file is exactly `total` bytes: full 4,000-character triggers, then one
    that makes up the rest."""
    base = load_record(RecordType.RISK)
    triggers: list[str] = []
    while True:
        remaining = total - len(emit(base.model_copy(update={"triggers": (*triggers, "")})).content)
        if remaining <= 4000:
            triggers.append("x" * remaining)
            return base.model_copy(update={"triggers": tuple(triggers)})
        triggers.append("x" * 4000)


def test_a_file_of_exactly_the_loader_limit_is_written() -> None:
    model = sized(MAX_BYTES)
    assert len(emit(model).content) == MAX_BYTES
    assert reload(Risk, emit(model).content) == model


def test_a_file_one_byte_over_the_loader_limit_is_refused() -> None:
    with pytest.raises(EmitError) as caught:
        emit(sized(MAX_BYTES + 1))
    assert caught.value.path == ""
    assert "256 KiB" in str(caught.value)


# -- the Emitted type --------------------------------------------------------------------------


def test_emit_returns_an_emitted_that_holds_the_bytes() -> None:
    written = emit(load_record(RecordType.RISK))
    assert isinstance(written, Emitted)
    assert written.content == MINIMAL_RISK


@pytest.mark.parametrize("token", [None, object(), b"", 0, "token"])
def test_an_emitted_can_not_be_made_without_the_modules_token(token: object) -> None:
    with pytest.raises(TypeError, match="only emit"):
        Emitted(b"x", token)


def test_an_emitted_needs_a_token_argument_at_all() -> None:
    with pytest.raises(TypeError):
        Emitted(b"x")  # type: ignore[call-arg]


def test_an_emitted_can_not_be_changed() -> None:
    written = emit(load_record(RecordType.RISK))
    with pytest.raises(AttributeError):
        written._content = b"other"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        written.content = b"other"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        del written._content
    with pytest.raises(AttributeError):
        written.extra = 1  # type: ignore[attr-defined]
    assert written.content == MINIMAL_RISK


def test_an_emitted_shows_its_size_and_never_its_content() -> None:
    written = emit(load_record(RecordType.RISK))
    assert repr(written) == f"Emitted({len(MINIMAL_RISK)} bytes)"  # exact: no content can be in it
