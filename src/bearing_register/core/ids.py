"""Record types, their prefixes and folders, and record IDs (PRD 5.1).

An ID is the prefix, a dash and a zero-padded number: R-0042. Numbers start at 1,
are padded to four digits and grow past 9999 with no extra zeros. IDs are compared
as (prefix, number), never as text, so R-10000 sorts after R-9999.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from bearing_register.errors import InputError


class RecordType(Enum):
    """One row per record type: (prefix, folder)."""

    RISK = ("R", "risks")
    ISSUE = ("I", "issues")
    FINDING = ("F", "findings")
    CONTROL = ("C", "controls")
    ACCEPTANCE = ("A", "acceptances")

    @property
    def prefix(self) -> str:
        return self.value[0]

    @property
    def folder(self) -> str:
        return self.value[1]


# Assessments (AS-, v0.2) are reserved: they are not valid IDs yet.
RESERVED_PREFIXES = ("AS",)

# [0-9], not \d: \d also matches digits from other scripts. Matched with fullmatch, so a
# trailing newline is not accepted.
ID_PATTERN = re.compile(r"(?P<prefix>[RIFCA])-(?P<number>[0-9]{4}|[1-9][0-9]{4,})")

ID_WIDTH = 4


@dataclass(frozen=True, order=True)
class RecordId:
    prefix: str
    number: int

    def __str__(self) -> str:
        return format_id(self.prefix, self.number)


def type_for_prefix(prefix: str) -> RecordType:
    for record_type in RecordType:
        if record_type.prefix == prefix:
            return record_type
    raise InputError("unknown record ID prefix")


def parse_id(text: str) -> RecordId:
    """Parse an ID such as R-0042, or raise InputError. R-0000 is refused: IDs start at 1."""
    match = ID_PATTERN.fullmatch(text)
    if match is None:
        raise InputError("a record ID looks like R-0042: a prefix, a dash and at least four digits")
    number = int(match["number"])
    if number < 1:
        raise InputError("record IDs start at 1")
    return RecordId(match["prefix"], number)


def format_id(prefix: str, number: int) -> str:
    type_for_prefix(prefix)
    if number < 1:
        raise InputError("record IDs start at 1")
    return f"{prefix}-{number:0{ID_WIDTH}d}"


def next_id(prefix: str, existing_ids: Iterable[str]) -> str:
    """The highest number of this prefix plus one, starting at 1.

    Entries that are not valid IDs, or have another prefix, are ignored: lint reports
    them, and an invalid ID can't collide with one minted here.
    """
    highest = 0
    for text in existing_ids:
        try:
            found = parse_id(text)
        except InputError:
            continue
        if found.prefix == prefix:
            highest = max(highest, found.number)
    return format_id(prefix, highest + 1)
