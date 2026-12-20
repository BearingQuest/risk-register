"""The one way brg writes a record or config file: a validated model in, canonical bytes out.

The form is fixed so that `emit(model)`, loaded and validated again, gives an equal model and
emitting that gives the same bytes: UTF-8 with no BOM, LF line ends, a two-space indent, block
style, fields in the model's order, unset optional fields left out, and one final newline.

Free text is always a double-quoted literal, so to the strict loader it is text whatever it
says (`no`, `null`, `0123`, `1e3`, `---`, `&a`). Values with a fixed shape (bools, whole numbers,
decimals, dates, enum words and record IDs) are written plain, as in a hand-written file. Each
string and key is checked against the E410 character set first, so brg can't write a file that
lint refuses. Nothing here reads or writes a file; the bytes go to `registerfs`.
"""

import json
import re
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import final

from pydantic import BaseModel

from bearing_register.core.ids import RecordId
from bearing_register.core.text_safety import has_unsafe
from bearing_register.errors import EmitError
from bearing_register.yamlio.loader import MAX_BYTES, is_ambiguous_plain

# Written by brg alone, and nothing in M1 sets it (R13): never part of the output.
NEVER_WRITTEN = frozenset({"computed"})

_SAFE_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
# YAML reads these as line breaks inside double quotes, and json.dumps leaves them raw.
_LINE_BREAKS = str.maketrans({"\u2028": "\\u2028", "\u2029": "\\u2029", "\x85": "\\x85"})

type Entry = tuple[str, str, object]  # the key as written, its field path, its value

# Held by this module alone: only `emit` can make an `Emitted`.
_TOKEN = object()


@final
class Emitted:
    """The bytes of a register file that `emit` made. `RegisterFs` writes nothing else.

    A guardrail, not a guarantee. The constructor wants a module-private token and raises
    `TypeError` without it, the object can't be changed, and the writers' parameters are typed
    `Emitted` (mypy strict) and checked at run time, with an architecture test that nothing else
    in `src/` constructs one or names the token. Python can't stop `object.__new__(Emitted)` or
    a determined caller; the three layers make a slip loud, not a bypass impossible.
    """

    __slots__ = ("_content",)
    _content: bytes

    def __init__(self, content: bytes, token: object) -> None:
        if token is not _TOKEN:
            raise TypeError("only emit() makes an Emitted")
        object.__setattr__(self, "_content", content)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("an Emitted can't be changed")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("an Emitted can't be changed")

    @property
    def content(self) -> bytes:
        return self._content

    def __repr__(self) -> str:
        return f"Emitted({len(self._content)} bytes)"


def double_quoted(text: str) -> str:
    """The text as one double-quoted YAML literal on one line.

    JSON's escapes are all YAML's, and the three characters YAML treats as line breaks are
    written as ASCII escapes. It accepts any text; `emit` refuses unsafe characters first.
    """
    return json.dumps(text, ensure_ascii=False).translate(_LINE_BREAKS)


def emit(model: BaseModel) -> Emitted:
    """The canonical file for a record or config model, or raise `EmitError`."""
    lines: list[str] = []
    for key, path, value in _model_entries(model, ""):
        lines += _entry(key, path, value, 0)
    data = ("\n".join(lines) + "\n").encode("utf-8")
    if len(data) > MAX_BYTES:
        raise EmitError("", f"the file would be larger than {MAX_BYTES // 1024} KiB")
    return Emitted(data, _TOKEN)


def _join(path: str, name: str) -> str:
    return f"{path}.{name}" if path else name


def _model_entries(model: BaseModel, path: str) -> list[Entry]:
    entries: list[Entry] = []
    for name in type(model).model_fields:
        value = getattr(model, name)
        if name in NEVER_WRITTEN:
            if value is not None:
                raise EmitError(_join(path, name), "values brg computes are never written by hand")
            continue
        if value is not None:
            entries.append((name, _join(path, name), value))
    return entries


def _dict_entries(mapping: dict[str, object], path: str) -> list[Entry]:
    where = _join(path, "<key>")
    return [(_word(key, where), where, value) for key, value in mapping.items()]


def _entries(value: BaseModel | dict[str, object], path: str) -> list[Entry]:
    if isinstance(value, BaseModel):
        return _model_entries(value, path)
    return _dict_entries(value, path)


def _entry(key: str, path: str, value: object, indent: int) -> list[str]:
    pad = " " * indent
    if isinstance(value, BaseModel | dict):
        entries = _entries(value, path)
        if not entries:
            return [f"{pad}{key}: {{}}"]
        lines = [f"{pad}{key}:"]
        for child_key, child_path, child in entries:
            lines += _entry(child_key, child_path, child, indent + 2)
        return lines
    if isinstance(value, tuple):
        if not value:
            return [f"{pad}{key}: []"]
        lines = [f"{pad}{key}:"]
        for number, item in enumerate(value):
            lines += _item(item, f"{path}[{number}]", indent + 2)
        return lines
    return [f"{pad}{key}: {_scalar(value, path)}"]


def _item(item: object, path: str, indent: int) -> list[str]:
    pad = " " * indent
    if not isinstance(item, BaseModel | dict):
        return [f"{pad}- {_scalar(item, path)}"]
    entries = _entries(item, path)
    if not entries:
        return [f"{pad}- {{}}"]
    lines: list[str] = []
    for key, child_path, child in entries:
        lines += _entry(key, child_path, child, indent + 2)
    # "- " is two columns wide, so the first key takes the place of the first indent.
    lines[0] = f"{pad}- {lines[0][indent + 2 :]}"
    return lines


def _scalar(value: object, path: str) -> str:
    # bool before int (a bool is an int) and StrEnum before str (an enum is a str).
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        return _decimal(value, path)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, StrEnum):
        return _word(value.value, path)
    if isinstance(value, RecordId):
        return _word(str(value), path)
    if isinstance(value, str):
        return double_quoted(_safe(value, path))
    raise EmitError(path, "this value is of a kind brg doesn't write")


def _decimal(value: Decimal, path: str) -> str:
    """Fixed-point, with the digits the value has (`1.50` stays `1.50`). The loader reads no sign
    and no exponent, so negative zero is written as zero and any other sign is refused."""
    if not value.is_finite():
        raise EmitError(path, "a number must be a finite number")
    if value.is_zero():
        value = abs(value)
    elif value.is_signed():
        raise EmitError(path, "a number can't be negative")
    return format(value, "f")


def _safe(text: str, path: str) -> str:
    if has_unsafe(text):
        raise EmitError(path, "this holds a hidden or control character brg won't write")
    return text


def _word(text: str, path: str) -> str:
    """A key, enum word or ID: plain when it is a safe identifier another YAML tool would also
    read as text (the loader refuses a plain key such as `no` or `y`), else quoted."""
    _safe(text, path)
    if _SAFE_WORD.fullmatch(text) and not is_ambiguous_plain(text):
        return text
    return double_quoted(text)
