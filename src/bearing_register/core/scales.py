"""The fixed likelihood and impact scales (PRD 6).

Likelihood is loss events per year, in five fixed levels. Impact is the loss per event in
dollars, in five levels derived from the adopter's three tier edges E1 < E2 < E3. All
arithmetic is `Decimal`, never `float`, so a value on a boundary lands where the table says.

Boundary rule [proposal]: every band includes its lower end and excludes its upper end, so
0.05 events a year is low and a loss of exactly E1 is moderate. The top band is open: a
loss above 10 x E3 or more than 3 events a year is a serious risk, not an invalid one, so
classification never refuses a high value. Only a negative or non-finite value is refused.
The PRD's caps, 3 events a year and 10 x E3, are kept as `LIKELIHOOD_CAP` and
`IMPACT_CAP_FACTOR` for M2's cell ranges (PRD 6, "cells"). They do not limit classification.

The 25-cell lookup table is M2 and is not here.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from bearing_register.errors import ScaleError


class Level(StrEnum):
    VERY_LOW = "very_low"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    VERY_HIGH = "very_high"


LEVELS = tuple(Level)

LIKELIHOOD_CAP = Decimal(3)  # events a year; the top of the very_high anchor in PRD 6
IMPACT_CAP_FACTOR = Decimal(10)  # very_high ends at this many times E3 in PRD 6


@dataclass(frozen=True)
class Band:
    """One level's range: `lower` is included, `upper` is excluded, `None` means no upper end."""

    level: Level
    lower: Decimal
    upper: Decimal | None

    def contains(self, value: Decimal) -> bool:
        return value >= self.lower and (self.upper is None or value < self.upper)


def _bands(edges: tuple[Decimal, ...]) -> tuple[Band, ...]:
    """Five bands from four inner edges: [0, e0), [e0, e1), [e1, e2), [e2, e3), [e3, open)."""
    lowers = (Decimal(0), *edges)
    uppers: tuple[Decimal | None, ...] = (*edges, None)
    return tuple(
        Band(level, lower, upper)
        for level, lower, upper in zip(LEVELS, lowers, uppers, strict=True)
    )


LIKELIHOOD_BANDS = _bands(
    (Decimal("0.05"), Decimal("0.2"), Decimal("0.5"), Decimal("0.9")),
)


def check_edges(e1: Decimal, e2: Decimal, e3: Decimal) -> None:
    """Refuse tier edges that aren't positive dollar amounts with E1 < E2 < E3."""
    for edge in (e1, e2, e3):
        if not isinstance(edge, Decimal) or not edge.is_finite():
            raise ScaleError("tier edges must be finite decimal amounts")
    if not 0 < e1 < e2 < e3:
        raise ScaleError("tier edges must be positive and strictly increasing: E1 < E2 < E3")


def impact_bands(e1: Decimal, e2: Decimal, e3: Decimal) -> tuple[Band, ...]:
    """The five impact bands for the edges where Medium, High and Critical start.

    very_low is under E1/10, low is E1/10 to E1, moderate is E1 to E2, high is E2 to E3 and
    very_high is E3 and up (PRD 6 stops it at 10 x E3; see `impact_cap`).
    """
    check_edges(e1, e2, e3)
    return _bands((e1.scaleb(-1), e1, e2, e3))


def impact_cap(e3: Decimal) -> Decimal:
    """The PRD's nominal top of very_high, for M2's cell ranges. Not a limit."""
    return e3 * IMPACT_CAP_FACTOR


def classify(value: Decimal, bands: tuple[Band, ...]) -> Level:
    """The level whose band holds `value`. Raises ScaleError for a negative or non-finite value."""
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise ScaleError("a scale value must be a finite decimal of 0 or more")
    for band in bands:
        if band.contains(value):
            return band.level
    raise ScaleError("a scale value must be a finite decimal of 0 or more")  # pragma: no cover


def likelihood_level(events_per_year: Decimal) -> Level:
    return classify(events_per_year, LIKELIHOOD_BANDS)


def impact_level(loss: Decimal, bands: tuple[Band, ...]) -> Level:
    return classify(loss, bands)
