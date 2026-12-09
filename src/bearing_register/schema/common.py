"""Strict field types shared by every record model (R7).

Every scalar reaches these types as text from `yamlio`, and each type's BeforeValidator
parses that text exactly and returns the final value. Pydantic's lax coercion never runs:
`no` is not false, `0042` is not an int, `12/04/2026` is not a date. A plain (unquoted)
scalar arrives as `PlainStr` so free-text types can refuse one that another YAML tool would
read as a bool, number or date (BRG-E003).

Errors are fixed sentences. They never repeat the value that failed.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, InstanceOf
from pydantic_core import PydanticCustomError

from bearing_register.core.frameworks import ATTACK_PATTERN, CSF_CATEGORY_IDS, OWASP_PATTERN
from bearing_register.core.ids import RecordId, RecordType, parse_id
from bearing_register.core.scales import Level
from bearing_register.core.slug import SLUG_PATTERN
from bearing_register.errors import InputError
from bearing_register.yamlio.loader import Node, Scalar, Sequence, is_ambiguous_plain

MAX_TEXT = 4000
MAX_TITLE = 200
MAX_ITEMS = 100
MAX_ROLE = 64
MAX_URL = 2048

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_INT = re.compile(r"0|[1-9][0-9]*")
_DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,6})?")


class RecordModel(BaseModel):
    """Base for every record model: no unknown fields, no edits, no type coercion."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class PlainStr(str):
    """Text that was written without quotes. The loader's styles are lost on a plain `str`."""


@dataclass(frozen=True)
class TypeInfo:
    """What the field reference prints for a type: its name and its bound."""

    name: str
    bound: str = ""


type Items[T] = Annotated[tuple[T, ...], Field(max_length=MAX_ITEMS)]


def _at_least_one(value: tuple[Any, ...]) -> tuple[Any, ...]:
    """A list that is present must hold something. An after-validator, so one bad entry
    reports itself and not also an empty list (a `min_length` check counts only the
    entries that passed)."""
    if not value:
        raise PydanticCustomError("empty_list", "write at least one entry, or leave this field out")
    return value


type NonEmptyItems[T] = Annotated[
    tuple[T, ...], Field(max_length=MAX_ITEMS), AfterValidator(_at_least_one)
]


def required(meaning: str, *, proposal_type: bool = False, proposal_name: bool = False) -> Any:
    """A field that must be present. `meaning` is the description the field reference prints."""
    return Field(
        description=meaning,
        json_schema_extra={"proposal_type": proposal_type, "proposal_name": proposal_name},
    )


def optional(
    meaning: str, *, gate: str = "", proposal_type: bool = False, proposal_name: bool = False
) -> Any:
    """A field that may be left out. `gate` says when a later rule starts to require it."""
    return Field(
        default=None,
        description=meaning,
        json_schema_extra={
            "gate": gate,
            "proposal_type": proposal_type,
            "proposal_name": proposal_name,
        },
    )


def plain_tree(node: Node) -> object:
    """The loader's tree as dicts, tuples and text, the input the strict models accept.

    Unquoted scalars become `PlainStr`; quoted and block scalars stay plain `str`. Lists
    become tuples because strict mode refuses a list for a tuple field.
    """
    if isinstance(node, Scalar):
        return PlainStr(node.text) if node.style == "plain" else node.text
    if isinstance(node, Sequence):
        return tuple(plain_tree(item) for item in node.items)
    return {key: plain_tree(value) for key, value in node.entries.items()}


def require_text(value: object) -> str:
    if not isinstance(value, str):
        raise PydanticCustomError("not_text", "write this value as text")
    return value


def require_unambiguous_text(value: object) -> str:
    """The text, refusing an unquoted value another YAML tool would read as another type."""
    text = require_text(value)
    if isinstance(value, PlainStr) and is_ambiguous_plain(text):
        raise PydanticCustomError(
            "ambiguous_plain",
            "put this value in quotes; unquoted it could be read as another type",
        )
    return text


def _boundedrequire_text(maximum: int) -> BeforeValidator:
    def parse(value: object) -> str:
        text = require_unambiguous_text(value)
        if not text:
            raise PydanticCustomError("too_short", "this value can't be empty")
        if len(text) > maximum:
            raise PydanticCustomError(
                "too_long", "this value is longer than {maximum} characters", {"maximum": maximum}
            )
        return str(text)

    return BeforeValidator(parse)


Text = Annotated[
    str, _boundedrequire_text(MAX_TEXT), TypeInfo("text", f"1 to {MAX_TEXT:,} characters")
]
Title = Annotated[
    str, _boundedrequire_text(MAX_TITLE), TypeInfo("title", f"1 to {MAX_TITLE} characters")
]


def parse_bool(value: object) -> bool:
    text = require_text(value)
    if text == "true":
        return True
    if text == "false":
        return False
    raise PydanticCustomError("bad_bool", "write true or false")


Bool = Annotated[bool, BeforeValidator(parse_bool), TypeInfo("bool", "true or false")]


def int_parser(minimum: int, maximum: int) -> BeforeValidator:
    """A whole number written as 0 or digits with no leading zero, within the range."""

    def parse(value: object) -> int:
        text = require_text(value)
        if _INT.fullmatch(text) is None:
            raise PydanticCustomError("bad_int", "write a whole number with no leading zeros")
        number = int(text)
        if not minimum <= number <= maximum:
            raise PydanticCustomError(
                "int_range",
                "write a number from {minimum} to {maximum}",
                {"minimum": minimum, "maximum": maximum},
            )
        return number

    return BeforeValidator(parse)


def parse_decimal(value: object) -> Decimal:
    """A non-negative decimal written as plain digits. Never a float, never rounded."""
    text = require_text(value)
    if _DECIMAL.fullmatch(text) is None:
        raise PydanticCustomError(
            "bad_decimal",
            "write a number of 0 or more with up to 15 digits before the point and 6 after, "
            "no sign, exponent or separators",
        )
    return Decimal(text)


DecimalText = Annotated[
    Decimal,
    BeforeValidator(parse_decimal),
    TypeInfo("decimal", "0 or more; up to 15 digits and 6 decimals"),
]
# Same parsing as DecimalText. The band edges must also be above 0 and rise (`check_edges`),
# so the field reference says "more than 0".
PositiveDecimalText = Annotated[
    Decimal,
    BeforeValidator(parse_decimal),
    TypeInfo("decimal", "more than 0; up to 15 digits and 6 decimals"),
]


def parse_iso_date(value: object) -> date:
    text = require_text(value)
    if _ISO_DATE.fullmatch(text) is None:
        raise PydanticCustomError("bad_date", "write the date as YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise PydanticCustomError("bad_date", "write the date as YYYY-MM-DD") from None


IsoDate = Annotated[date, BeforeValidator(parse_iso_date), TypeInfo("date", "YYYY-MM-DD")]


def choices(enum_type: type[StrEnum]) -> str:
    """The enum's words as the field reference prints them."""
    return " | ".join(member.value for member in enum_type)


def enum_parser[E: StrEnum](enum_type: type[E]) -> BeforeValidator:
    """One of the enum's words, spelled exactly. Returns the member."""
    choices = ", ".join(member.value for member in enum_type)

    def parse(value: object) -> E:
        try:
            return enum_type(require_text(value))
        except ValueError:
            raise PydanticCustomError(
                "bad_choice", "use one of: {choices}", {"choices": choices}
            ) from None

    return BeforeValidator(parse)


class Tier(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


LevelField = Annotated[Level, enum_parser(Level), TypeInfo("level", "very_low to very_high")]
TierField = Annotated[Tier, enum_parser(Tier), TypeInfo("tier", "low to critical")]


def _record_id(value: object) -> RecordId:
    try:
        return parse_id(require_text(value))
    except InputError:
        raise PydanticCustomError("bad_id", "write a record ID such as R-0042") from None


def _ref_parser(record_type: RecordType | None) -> BeforeValidator:
    def parse(value: object) -> RecordId:
        found = _record_id(value)
        if record_type is not None and found.prefix != record_type.prefix:
            raise PydanticCustomError(
                "wrong_ref_type",
                "refer to a record whose ID starts with {prefix}-",
                {"prefix": record_type.prefix},
            )
        return found

    return BeforeValidator(parse)


RecordIdField = Annotated[
    InstanceOf[RecordId], BeforeValidator(_record_id), TypeInfo("id", "R-0042")
]
RiskRef = Annotated[InstanceOf[RecordId], _ref_parser(RecordType.RISK), TypeInfo("ref", "R-0042")]
IssueRef = Annotated[InstanceOf[RecordId], _ref_parser(RecordType.ISSUE), TypeInfo("ref", "I-0042")]
FindingRef = Annotated[
    InstanceOf[RecordId], _ref_parser(RecordType.FINDING), TypeInfo("ref", "F-0042")
]
ControlRef = Annotated[
    InstanceOf[RecordId], _ref_parser(RecordType.CONTROL), TypeInfo("ref", "C-0042")
]
AcceptanceRef = Annotated[
    InstanceOf[RecordId], _ref_parser(RecordType.ACCEPTANCE), TypeInfo("ref", "A-0042")
]
AnyRef = Annotated[InstanceOf[RecordId], _ref_parser(None), TypeInfo("ref", "any record ID")]
RiskId = Annotated[InstanceOf[RecordId], _ref_parser(RecordType.RISK), TypeInfo("id", "R-0042")]
IssueId = Annotated[InstanceOf[RecordId], _ref_parser(RecordType.ISSUE), TypeInfo("id", "I-0042")]
FindingId = Annotated[
    InstanceOf[RecordId], _ref_parser(RecordType.FINDING), TypeInfo("id", "F-0042")
]
ControlId = Annotated[
    InstanceOf[RecordId], _ref_parser(RecordType.CONTROL), TypeInfo("id", "C-0042")
]
AcceptanceId = Annotated[
    InstanceOf[RecordId], _ref_parser(RecordType.ACCEPTANCE), TypeInfo("id", "A-0042")
]


def parse_sha256(value: object) -> str:
    text = require_unambiguous_text(value)
    if _SHA256.fullmatch(text) is None:
        raise PydanticCustomError("bad_sha256", "write 64 lowercase hex characters")
    return text


Sha256 = Annotated[str, BeforeValidator(parse_sha256), TypeInfo("sha256", "64 lowercase hex")]


def parse_https_url(value: object) -> str:
    """A shape check only: https, a host, no credentials. Link rules E400-E404 come later."""
    text = require_text(value)
    bad = PydanticCustomError("bad_url", "write a full https:// link")
    if len(text) > MAX_URL or not text.startswith("https://"):
        raise bad
    if any(char.isspace() or unicodedata.category(char) == "Cc" for char in text):
        raise bad
    try:
        parts = urlsplit(text)
        host = parts.hostname
    except ValueError:
        raise bad from None
    if parts.scheme != "https" or not host or "@" in parts.netloc:
        raise bad
    return text


HttpsUrl = Annotated[
    str, BeforeValidator(parse_https_url), TypeInfo("https link", f"up to {MAX_URL:,} characters")
]


def parse_role(value: object) -> str:
    text = require_unambiguous_text(value)
    if len(text) > MAX_ROLE or SLUG_PATTERN.fullmatch(text) is None:
        raise PydanticCustomError(
            "bad_role",
            "write a role as lowercase words joined by hyphens, up to {maximum} characters",
            {"maximum": MAX_ROLE},
        )
    return text


Role = Annotated[str, BeforeValidator(parse_role), TypeInfo("role", f"up to {MAX_ROLE} characters")]


def parse_csf_id(value: object) -> str:
    text = require_text(value)
    if text not in CSF_CATEGORY_IDS:
        raise PydanticCustomError("bad_csf_id", "write a NIST CSF 2.0 category ID such as GV.RM")
    return text


CsfId = Annotated[str, BeforeValidator(parse_csf_id), TypeInfo("CSF 2.0 category ID", "GV.RM")]


def parse_tag(value: object) -> str:
    text = require_text(value)
    if ATTACK_PATTERN.fullmatch(text) is None and OWASP_PATTERN.fullmatch(text) is None:
        raise PydanticCustomError(
            "bad_tag",
            "write an ATT&CK technique ID such as T1566.001 or an OWASP Top 10 ID such as A01:2021",
        )
    return text


Tag = Annotated[str, BeforeValidator(parse_tag), TypeInfo("tag", "T1566.001 or A01:2021")]
