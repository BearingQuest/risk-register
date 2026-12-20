"""What `brg new` asks and how it words a choice (R15, R16, R17): pure text and rules, no I/O.

The menu is the four things a person can be adding. A title that reads like a gap (a missing
control, not something that could go wrong) is caught by its first words: whole words from the
start of the title, ignoring case, so "No backups" matches and "Notification delays" does not. A
level's choice line is built from the fixed likelihood bands and the adopter's impact bands, with
`Decimal` only, so a dollar amount never passes through a float.
"""

from collections.abc import Callable
from decimal import Decimal

from bearing_register.core.scales import Band
from bearing_register.core.text_safety import normalise

MENU = (
    ("Risk", "something that could go wrong"),
    ("Issue", "something that has already gone wrong"),
    ("Finding", "a problem an audit, test or review found"),
    ("Not sure", "answer a few yes/no questions instead"),
)
RISK, ISSUE, FINDING, NOT_SURE = range(len(MENU))

GAP_QUESTION = "This sounds like a finding. Keep as risk, or switch?"
GAP_HINT = (
    "A risk says what could go wrong, for example 'Attacker signs in with a stolen password'."
)
GAP_OPTIONS = ("Keep as a risk", "Switch to a finding")
KEEP_AS_RISK = 0

# The first words of a title that make it read like a gap. "lack of", "no" and "missing" are the
# PRD's (R17); the rest are [proposal]s of the same kind. "failure to" and "unable to" are left
# out on purpose: "Failure to patch lets an attacker in" is a risk.
GAP_OPENINGS: tuple[tuple[str, ...], ...] = (
    ("lack", "of"),
    ("no",),
    ("missing",),
    ("absence", "of"),
    ("insufficient",),
    ("inadequate",),
    ("without",),
)

# Punctuation that may wrap a word without changing which word it is: `"No backups"`, `No, ...`.
# A hyphen is not here, so "No-one can ..." is the word "no-one", not "no".
_WRAPPING = ".,;:!?\"'()[]{}\u201c\u201d\u2018\u2019"


def menu_options() -> list[str]:
    """The menu's choice lines, each with its one-line definition."""
    return [f"{name}: {definition}" for name, definition in MENU]


def sounds_like_gap(title: str) -> bool:
    """Whether the title starts with one of `GAP_OPENINGS`, as whole words, ignoring case."""
    words = [word for word in (w.strip(_WRAPPING) for w in normalise(title).split()) if word]
    return any(tuple(words[: len(opening)]) == opening for opening in GAP_OPENINGS)


def level_name(band: Band) -> str:
    return band.level.value.replace("_", " ").capitalize()


def _plain(amount: Decimal) -> str:
    """A decimal as digits: no exponent, no trailing zeros (`Decimal(1E+5)` reads `100000`)."""
    return format(amount.normalize(), "f")


def _dollars(amount: Decimal) -> str:
    """Whole dollars with separators; an amount with cents always shows both digits."""
    text = format(amount.normalize(), ",f")
    if "." in text and len(text.rsplit(".", 1)[1]) == 1:
        text += "0"
    return "$" + text


def _span(band: Band, show: Callable[[Decimal], str]) -> str:
    """The band's range in words: lower ends are included, upper ends are not, the top is open."""
    if band.upper is None:
        return f"{show(band.lower)} or more"
    if band.lower == 0:
        return f"under {show(band.upper)}"
    return f"{show(band.lower)} to under {show(band.upper)}"


def likelihood_line(band: Band) -> str:
    """`Moderate: 0.2 to under 0.5 loss events a year`."""
    return f"{level_name(band)}: {_span(band, _plain)} loss events a year"


def impact_line(band: Band) -> str:
    """`High: $1,000,000 to under $5,000,000 a loss`."""
    return f"{level_name(band)}: {_span(band, _dollars)} a loss"
