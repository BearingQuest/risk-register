import pytest

from bearing_register.errors import RecordFileError
from bearing_register.yamlio.loader import (
    MAX_BYTES,
    MAX_DEPTH,
    Mapping,
    Scalar,
    Sequence,
    is_ambiguous_plain,
    load_mapping,
)


def load(text: str) -> Mapping:
    return load_mapping(text.encode("utf-8"))


def scalar(node: object) -> Scalar:
    assert isinstance(node, Scalar)
    return node


def refused(data: bytes | str) -> RecordFileError:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    with pytest.raises(RecordFileError) as caught:
        load_mapping(raw)
    return caught.value


def test_scalars_stay_text_with_their_line_and_style() -> None:
    root = load("id: R-0042\ntitle: \"no\"\nnote: 'a: b'\nbody: |\n  one\n  two\n")
    assert root.entries["id"] == Scalar("R-0042", 1, "plain")
    assert root.entries["title"] == Scalar("no", 2, "quoted")
    assert root.entries["note"] == Scalar("a: b", 3, "quoted")
    assert root.entries["body"] == Scalar("one\ntwo\n", 4, "block")
    assert root.key_lines == {"id": 1, "title": 2, "note": 3, "body": 4}


def test_values_that_other_tools_retype_are_kept_as_written() -> None:
    root = load("a: no\nb: 0042\nc: 2026-12-02\nd: 1e3\ne: ~\nf: yes\n")
    assert {key: scalar(node).text for key, node in root.entries.items()} == {
        "a": "no",
        "b": "0042",
        "c": "2026-12-02",
        "d": "1e3",
        "e": "~",
        "f": "yes",
    }


def test_an_empty_value_is_an_empty_plain_scalar() -> None:
    assert load("a:\n").entries["a"] == Scalar("", 1, "plain")


def test_nested_mappings_and_sequences_in_block_and_flow_style() -> None:
    root = load("a:\n  - x\n  - b: 1\nc: {d: e}\nf: [g, h]\n")
    first = root.entries["a"]
    assert isinstance(first, Sequence)
    assert first.items[0] == Scalar("x", 2, "plain")
    inner = first.items[1]
    assert isinstance(inner, Mapping)
    assert inner.entries == {"b": Scalar("1", 3, "plain")}
    flow_map = root.entries["c"]
    assert isinstance(flow_map, Mapping)
    assert flow_map.entries == {"d": Scalar("e", 4, "plain")}
    flow_seq = root.entries["f"]
    assert isinstance(flow_seq, Sequence)
    assert [scalar(item).text for item in flow_seq.items] == ["g", "h"]


def test_comments_are_ignored() -> None:
    root = load("# heading\na: b  # trailing\n")
    assert root.entries == {"a": Scalar("b", 2, "plain")}


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("a: 1\na: 2\n", "BRG-E002"),
        ("a: &x 1\nb: *x\n", "BRG-E002"),
        ("a: &x 1\n", "BRG-E002"),
        ("a: !!str 1\n", "BRG-E002"),
        ("a: !custom 1\n", "BRG-E002"),
        ("base: {x: 1}\nb:\n  <<: {y: 2}\n", "BRG-E002"),
        ("? [a, b]\n: c\n", "BRG-E002"),
        ("? {a: b}\n: c\n", "BRG-E002"),
        ("%YAML 1.1\n---\na: b\n", "BRG-E002"),
        ("%TAG ! tag:example.com,2026:\n---\na: b\n", "BRG-E002"),
        ("no: 1\n", "BRG-E003"),
        ("0042: 1\n", "BRG-E003"),
        ("a: 1\n---\nb: 2\n", "BRG-E001"),
        ("", "BRG-E001"),
        ("# nothing but a comment\n", "BRG-E001"),
        ("- a\n- b\n", "BRG-E001"),
        ("just text\n", "BRG-E001"),
        ("---\n", "BRG-E001"),
        ("a: [b\n", "BRG-E001"),
        ("a:\tb: c\n", "BRG-E001"),
        ("a: \x07\n", "BRG-E001"),
    ],
)
def test_unsafe_or_ambiguous_yaml_is_refused_with_its_rule_code(text: str, code: str) -> None:
    assert refused(text).code == code


def test_an_alias_is_refused_as_an_alias() -> None:
    error = refused("a: *x\n")
    assert error.code == "BRG-E002"
    assert "aliases" in str(error)


def test_a_quoted_key_that_looks_like_a_boolean_is_allowed() -> None:
    assert list(load('"no": 1\n').entries) == ["no"]


def test_a_quoted_merge_key_is_just_a_field_name() -> None:
    assert list(load('"<<": 1\n').entries) == ["<<"]


def test_errors_carry_the_line() -> None:
    assert refused("a: 1\nb: 2\na: 3\n").line == 3
    assert refused("a: 1\nb: [c\n").line is not None


def test_errors_never_repeat_text_from_the_file() -> None:
    canary = "hunter2-do-not-echo"
    messages = [
        str(refused(f"{canary}: 1\n{canary}: 2\n")),
        str(refused(f"a: &{canary} 1\n")),
        str(refused(f"a: !{canary} 1\n")),
        str(refused(f"a: [{canary}\n")),
        str(refused(f"- {canary}\n")),
    ]
    assert all(canary not in message for message in messages)


def test_a_file_of_exactly_the_size_limit_loads_and_one_byte_more_is_refused() -> None:
    prefix = 'a: "'
    suffix = '"\n'
    filler = "x" * (MAX_BYTES - len(prefix) - len(suffix))
    at_limit = f"{prefix}{filler}{suffix}"
    assert len(at_limit) == MAX_BYTES
    assert len(scalar(load(at_limit).entries["a"]).text) == len(filler)
    error = refused(f"{prefix}{filler}x{suffix}")
    assert error.code == "BRG-E004"  # the size limit is E004 on every path (registerfs too)


def test_nesting_at_the_limit_loads_and_one_level_more_is_refused() -> None:
    def nested(levels: int) -> str:
        return "a: " + "[" * levels + "]" * levels + "\n"

    # The top-level mapping is level 1, so the mapping plus MAX_DEPTH - 1 sequences fit.
    assert load(nested(MAX_DEPTH - 1)).entries["a"]
    error = refused(nested(MAX_DEPTH))
    assert error.code == "BRG-E002"
    assert error.line == 1


def test_a_utf8_byte_order_mark_is_refused() -> None:
    error = refused(b"\xef\xbb\xbfa: b\n")
    assert error.code == "BRG-E001"
    assert "byte order mark" in str(error)


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le"])
def test_utf16_and_utf32_are_refused(encoding: str) -> None:
    error = refused("a: b\n".encode(encoding))
    assert error.code == "BRG-E001"
    assert "UTF-16 or UTF-32" in str(error)


def test_invalid_utf8_is_refused_not_replaced() -> None:
    error = refused(b"a: caf\xe9\n")
    assert error.code == "BRG-E001"
    assert "not valid UTF-8" in str(error)


def test_non_ascii_utf8_text_loads_unchanged() -> None:
    assert scalar(load("a: café ☕\n").entries["a"]).text == "café ☕"


AMBIGUOUS = [
    # booleans and nulls, any case
    "no", "No", "NO", "yes", "Yes", "on", "off", "true", "False", "y", "N", "null", "Null", "~", "",
    # numbers, including leading zeros, octal, hex and sexagesimal
    "0", "42", "0042", "-7", "+7", "1_000", "0o17", "0x1F", "017", "1.5", "1e3", "12:30", "1:30:00",
    ".inf", "-.INF", ".nan",
    # dates and the other special values
    "2026-12-02", "2026-12-02 10:00:00", "<<", "=",
]  # fmt: skip


@pytest.mark.parametrize("text", AMBIGUOUS)
def test_text_other_yaml_tools_would_retype_is_ambiguous_when_plain(text: str) -> None:
    assert is_ambiguous_plain(text)


@pytest.mark.parametrize(
    "text",
    [
        "R-0042",
        "Attacker signs in",
        "no one reads it",
        "nope",
        "yes please",
        "1.2.3",
        "v1",
        "A-1:b",
    ],
)
def test_ordinary_text_is_not_ambiguous(text: str) -> None:
    assert not is_ambiguous_plain(text)


# -- which layer catches which character (BRG-E410 catches what the loader lets through) --------
# PyYAML's reader refuses a raw C0 or C1 control (except tab, LF, CR and U+0085) and U+FFFE and
# U+FFFF, with no line. A raw U+0085, U+2028 or U+2029 is a line break to the scanner, so in a
# plain scalar, a block scalar or a key it breaks the syntax; in a double-quoted scalar U+0085 is
# folded to a space (nothing is left to find) and U+2028 and U+2029 are kept. Everything else
# (format, private-use, unassigned, filler characters) loads, and so does any character written as
# an escape: those are E410's, in tests/test_lint_text.py.

RAW_REFUSED = [
    "\x00",
    "\x07",
    "\x08",
    "\x0b",
    "\x0c",
    "\x0e",
    "\x1f",
    "\x7f",
    "\x80",
    "\x84",
    "\x86",
    "\x9f",
    "\U0000fffe",
    "\U0000ffff",
]


@pytest.mark.parametrize("char", RAW_REFUSED)
@pytest.mark.parametrize(
    "template",
    ["a: x{c}y\n", 'a: "x{c}y"\n', "a: |\n  x{c}y\n", '"k{c}k": v\n'],
    ids=["plain", "quoted", "block", "key"],
)
def test_a_raw_control_or_noncharacter_is_refused_by_the_loader(char: str, template: str) -> None:
    assert refused(template.format(c=char)).code == "BRG-E001"


@pytest.mark.parametrize("char", ["\x85", "\U00002028", "\U00002029"])
@pytest.mark.parametrize(
    "template", ["a: x{c}y\n", "a: |\n  x{c}y\n", '"k{c}k": v\n'], ids=["plain", "block", "key"]
)
def test_a_raw_line_break_character_outside_quotes_is_refused_by_the_loader(
    char: str, template: str
) -> None:
    assert refused(template.format(c=char)).code == "BRG-E001"


def test_a_raw_nel_inside_double_quotes_is_folded_to_a_space() -> None:
    """Nothing is left of the character for a rule to find, so the loader is the layer."""
    assert scalar(load('a: "x\x85y"\n').entries["a"]).text == "x y"


@pytest.mark.parametrize("char", ["\U00002028", "\U00002029"])
def test_a_raw_line_or_paragraph_separator_inside_double_quotes_is_kept(char: str) -> None:
    assert scalar(load(f'a: "x{char}y"\n').entries["a"]).text == f"x{char}y"


@pytest.mark.parametrize(
    "char",
    [
        "\U0000200b",  # zero width space
        "\U0000202e",  # right-to-left override
        "\U00002066",  # left-to-right isolate
        "\U0000feff",  # a BOM in the middle of text
        "\U0000e000",  # private use
        "\U0000fdd0",  # unassigned for good
        "\U000e0041",  # a tag character
        "\U0000115f",  # a Hangul filler
        "\U00002800",  # braille blank
        "\U000e0100",  # a variation selector
    ],
)
def test_a_format_private_use_unassigned_or_filler_character_loads_in_a_value_and_a_key(
    char: str,
) -> None:
    root = load(f'a: "x{char}y"\n"k{char}k": v\n')
    assert scalar(root.entries["a"]).text == f"x{char}y"
    assert f"k{char}k" in root.entries


@pytest.mark.parametrize(
    "escape",
    ["\\x07", "\\0", "\\x7f", "\\x80", "\\x85", "\\N", "\\L", "\\P", "\\ufffe", "\\ud800"],
)
def test_a_character_written_as_an_escape_gets_past_the_loader(escape: str) -> None:
    text = scalar(load(f'a: "x{escape}y"\n').entries["a"]).text
    assert len(text) == 3
    assert text[0] == "x"
    assert text[2] == "y"
