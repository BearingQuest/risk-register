"""The lint rule registry.

A rule is its documentation: code, title, why, a fix line and a passing and a failing example
register. `brg explain` prints these objects and the R94 test runs them, so the text can't drift
from the behavior. A bad registration fails at import, so a rule with no fix text, no examples or
a code outside its group never ships.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

CODE_PATTERN = re.compile(r"^BRG-[EW][0-9]{3}$")

type Area = Literal["setup", "lifecycle", "change", "content"]
type Severity = Literal["error", "warning"]
type Example = Mapping[str, str]

# R38: the hundreds digit of the code says the area.
AREA_DIGITS: dict[str, frozenset[str]] = {
    "setup": frozenset("01"),
    "lifecycle": frozenset("2"),
    "change": frozenset("3"),
    "content": frozenset("4"),
}

# Codes held back for a later milestone; `brg explain` says which.
RESERVED: Mapping[str, str] = MappingProxyType(
    {"BRG-E101": "M2", "BRG-W110": "M2", "BRG-W021": "M3", "BRG-E214": "M3"}
)


@dataclass(frozen=True)
class Rule:
    """`why` is the one sentence of the message and may hold one `{field}` token."""

    code: str
    severity: Severity
    area: Area
    title: str
    why: str
    fix: str
    passing: Example
    failing: Example


RULES: dict[str, Rule] = {}


def rule[F: Callable[..., object]](
    code: str,
    *,
    area: Area,
    title: str,
    why: str,
    fix: str,
    passing: Example,
    failing: Example,
) -> Callable[[F], F]:
    """Register a rule and return the decorated function unchanged."""
    if not CODE_PATTERN.fullmatch(code):
        raise ValueError(f"{code!r} is not a rule code like BRG-E108")
    if code in RESERVED:
        raise ValueError(f"{code} is reserved for {RESERVED[code]}")
    if code in RULES:
        raise ValueError(f"{code} is already registered")
    if code[5] not in AREA_DIGITS[area]:
        raise ValueError(f"{code} is outside the {area} group (R38)")
    if not fix.strip():
        raise ValueError(f"{code} has no Fix text")
    if not passing or not failing:
        raise ValueError(f"{code} needs a passing and a failing example")
    severity: Severity = "error" if code[4] == "E" else "warning"
    RULES[code] = Rule(code, severity, area, title, why, fix, passing, failing)

    def keep(function: F) -> F:
        return function

    return keep
