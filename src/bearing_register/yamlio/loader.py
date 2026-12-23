"""Strict YAML loading for register files.

Bytes in, a tree of text out. The file must be UTF-8. PyYAML's parser reads the
text, but its resolvers and constructors never turn a value into a bool, number
or date: every scalar stays the text that was written, with its line number and
whether it was quoted. The schema then parses typed fields from that text, so
`no` is never read as false and `0042` never loses its zeros.

Anything that would hide or change meaning is refused: duplicate keys, anchors
and aliases, explicit tags, merge keys, directives, more than one document,
complex keys, oversized files and deep nesting. Errors name a rule code and a
line, never a value from the file.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal, cast

import yaml
from yaml import events as yaml_events

from bearing_register.errors import RecordFileError

MAX_BYTES = 256 * 1024
MAX_DEPTH = 16

_UTF8_BOM = b"\xef\xbb\xbf"
_UTF32_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
_SAVE_AS_UTF8 = "save the file as UTF-8 without a byte order mark"

# What PyYAML's YAML 1.1 resolvers call a string, plus what YAML 1.2 tools and
# the 1.1 spec read as something else: numbers such as 0042 and 1e3, 0o octals, y and n.
_resolve = cast(
    "Callable[[type[yaml.ScalarNode], str, tuple[bool, bool]], str]",
    yaml.resolver.Resolver().resolve,
)
_STR_TAG = "tag:yaml.org,2002:str"
_EXTRA_AMBIGUOUS = re.compile(
    r"[-+]?(?:[0-9][0-9_]*(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?|0o[0-7]+|[yYnN]"
)


@dataclass(frozen=True)
class Scalar:
    """One value as written. `style` says whether the text was quoted."""

    text: str
    line: int
    style: Literal["plain", "quoted", "block"]


@dataclass(frozen=True)
class Sequence:
    items: tuple[Node, ...]
    line: int


@dataclass(frozen=True)
class Mapping:
    """Fields in file order. `key_lines` gives the line each key was written on."""

    entries: dict[str, Node]
    key_lines: dict[str, int]
    line: int


Node = Scalar | Sequence | Mapping


def is_ambiguous_plain(text: str) -> bool:
    """True if another YAML tool would read this unquoted text as something but a string.

    The empty text counts: written plain, it is a null.
    """
    if _resolve(yaml.ScalarNode, text, (True, False)) != _STR_TAG:
        return True
    return _EXTRA_AMBIGUOUS.fullmatch(text) is not None


def load_mapping(data: bytes) -> Mapping:
    """Parse one register file into its top-level mapping, or raise RecordFileError."""
    text = _decode(data)
    try:
        return _parse(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        line = mark.line + 1 if mark is not None else None
        raise RecordFileError("BRG-E001", "the file is not valid YAML", line) from None


def has_comment(data: bytes) -> bool:
    """Whether a register file holds a YAML comment, which brg's canonical writer would drop.

    PyYAML's parser throws comments away before any event exists, so this scans tokens beside the
    loader. A comment is a `#` in the text between two tokens: a quoted scalar, a plain scalar
    (`a#b`) and a block scalar's body are inside their own token and never count. The one comment
    inside a token's span is a block scalar's header (`key: | # note`), so each block scalar's
    first line is read too. Call it on a file `load_mapping` accepted; it raises `RecordFileError`
    (BRG-E001) for the bytes `load_mapping` refuses and for text the scanner refuses.
    """
    text = _decode(data)
    try:
        covered = 0
        for token in yaml.scan(text, Loader=yaml.SafeLoader):
            start = cast("yaml.Mark", token.start_mark).index
            end = cast("yaml.Mark", token.end_mark).index
            if start > covered and "#" in text[covered:start]:
                return True
            if isinstance(token, yaml.ScalarToken) and token.style in ("|", ">"):
                header = text[start:end].split("\n", 1)[0]
                if "#" in header:
                    return True
            covered = max(covered, end)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        line = mark.line + 1 if mark is not None else None
        raise RecordFileError("BRG-E001", "the file is not valid YAML", line) from None
    return False


def _decode(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        # BRG-E004 like `registerfs`'s refusal: one code for the size limit, whichever path hits it.
        raise RecordFileError("BRG-E004", f"the file is larger than {MAX_BYTES // 1024} KiB")
    if data.startswith(_UTF8_BOM):
        raise RecordFileError(
            "BRG-E001", f"the file starts with a byte order mark; {_SAVE_AS_UTF8}"
        )
    if data.startswith((*_UTF32_BOMS, *_UTF16_BOMS)) or b"\x00" in data:
        raise RecordFileError("BRG-E001", f"the file is UTF-16 or UTF-32; {_SAVE_AS_UTF8}")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise RecordFileError("BRG-E001", f"the file is not valid UTF-8; {_SAVE_AS_UTF8}") from None


def _parse(text: str) -> Mapping:
    events = yaml.parse(text, Loader=yaml.SafeLoader)
    next(events)  # stream start
    first = next(events)
    if not isinstance(first, yaml_events.DocumentStartEvent):
        raise RecordFileError("BRG-E001", "the file is empty")
    if first.version is not None or first.tags:
        raise RecordFileError("BRG-E002", "YAML directives are not allowed", _line(first))
    root = _build(next(events), events, 1)
    next(events)  # document end
    if not isinstance(next(events), yaml_events.StreamEndEvent):
        raise RecordFileError("BRG-E001", "the file holds more than one YAML document")
    if not isinstance(root, Mapping):
        raise RecordFileError(
            "BRG-E001", "the file must hold one mapping of field names to values", root.line
        )
    return root


def _line(event: yaml_events.Event) -> int:
    return cast("yaml.Mark", event.start_mark).line + 1


def _build(event: yaml_events.Event, events: Iterator[yaml_events.Event], depth: int) -> Node:
    line = _line(event)
    if isinstance(event, yaml_events.AliasEvent):
        raise RecordFileError("BRG-E002", "aliases are not allowed", line)
    if getattr(event, "anchor", None) is not None:
        raise RecordFileError("BRG-E002", "anchors are not allowed", line)
    if getattr(event, "tag", None) is not None:
        raise RecordFileError("BRG-E002", "explicit YAML tags are not allowed", line)
    if isinstance(event, yaml_events.ScalarEvent):
        return Scalar(str(event.value), line, _style(event.style))
    if depth > MAX_DEPTH:
        raise RecordFileError("BRG-E002", f"values are nested more than {MAX_DEPTH} levels", line)
    if isinstance(event, yaml_events.SequenceStartEvent):
        items: list[Node] = []
        while not isinstance(item := next(events), yaml_events.SequenceEndEvent):
            items.append(_build(item, events, depth + 1))
        return Sequence(tuple(items), line)
    return _build_mapping(events, depth, line)


def _build_mapping(events: Iterator[yaml_events.Event], depth: int, line: int) -> Mapping:
    entries: dict[str, Node] = {}
    key_lines: dict[str, int] = {}
    while not isinstance(key_event := next(events), yaml_events.MappingEndEvent):
        key = _build(key_event, events, depth + 1)
        if not isinstance(key, Scalar):
            raise RecordFileError("BRG-E002", "a field name must be plain text", key.line)
        if key.text == "<<" and key.style == "plain":
            raise RecordFileError("BRG-E002", "merge keys are not allowed", key.line)
        if key.style == "plain" and is_ambiguous_plain(key.text):
            raise RecordFileError(
                "BRG-E003", "a field name another YAML tool would not read as text", key.line
            )
        if key.text in entries:
            raise RecordFileError("BRG-E002", "a field name is used twice", key.line)
        entries[key.text] = _build(next(events), events, depth + 1)
        key_lines[key.text] = key.line
    return Mapping(entries, key_lines, line)


def _style(style: str | None) -> Literal["plain", "quoted", "block"]:
    if style is None:
        return "plain"
    return "block" if style in "|>" else "quoted"
