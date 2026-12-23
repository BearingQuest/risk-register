"""What `brg new` asks and how it words a choice (R15 to R20, R25): pure text and rules, no I/O.

The menu is the four things a person can be adding. A title that reads like a gap (a missing
control, not something that could go wrong) is caught by its first words: whole words from the
start of the title, ignoring case, so "No backups" matches and "Notification delays" does not. A
level's choice line is built from the fixed likelihood bands and the adopter's impact bands, with
`Decimal` only, so a dollar amount never passes through a float.

An issue or a finding asks a date, a source, a risk to link to and, for a scanner, the scanner's
finding ID. The checks behind those answers are here, each returning a fixed sentence for an answer
brg can't use (never the answer): a refusal is printed, so it must not repeat what was typed.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bearing_register.core.ids import RecordId
from bearing_register.core.rootcause import shorten
from bearing_register.core.scales import Band
from bearing_register.core.text_safety import has_unsafe, normalise
from bearing_register.core.titles import similarity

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


# -- the questions of an issue and a finding (R18, R19) ------------------------------------------

# ASCII digits only: `\d` would take other scripts' digits.
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
DATE_HINT = "YYYY-MM-DD"
NOT_A_DATE = "Type a date as YYYY-MM-DD, for example 2026-12-20."
AFTER_TODAY = "That date is after today."
BEFORE_TODAY = "That date is before today."


def parse_date(text: str) -> date | None:
    """`text` as a date if it is exactly `YYYY-MM-DD` and a real day, else None."""
    if _DATE.fullmatch(text) is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def refuse_event_date(text: str, today: date) -> str | None:
    """When something happened or was found: a real date, and not after today."""
    given = parse_date(text)
    if given is None:
        return NOT_A_DATE
    return AFTER_TODAY if given > today else None


def refuse_due_date(text: str) -> str | None:
    """A milestone's due date: `YYYY-MM-DD` and a real day. A date in the past or the future is
    fine: a milestone can be overdue, or far off."""
    return NOT_A_DATE if parse_date(text) is None else None


def refuse_fix_by(text: str, today: date) -> str | None:
    """A fix-by date: a real date, and today or later."""
    given = parse_date(text)
    if given is None:
        return NOT_A_DATE
    return BEFORE_TODAY if given < today else None


# The six sources of a finding, in the order R19 lists them: the schema's `found_by` value and the
# words the choice line shows. A test checks the values against the schema.
FOUND_BY = (
    ("external_audit", "External audit"),
    ("internal_audit", "Internal audit"),
    ("penetration_test", "Penetration test"),
    ("scanner", "Scanner"),
    ("access_review", "Access review"),
    ("other", "Other"),
)
SCANNER = "scanner"
_SCANNER_ID = re.compile(r"[A-Za-z0-9._:#-]{1,100}")
SCANNER_ID_MAX = 100
NOT_A_SCANNER_ID = (
    "Use up to 100 letters, digits and . _ - : # with no spaces, as the scanner shows it."
)


def refuse_scanner_id(text: str) -> str | None:
    """The scanner's own ID for a finding: 1 to 100 of `A-Z a-z 0-9 . _ - : #`, no spaces."""
    return None if _SCANNER_ID.fullmatch(text) else NOT_A_SCANNER_ID


NOT_A_LINK = "That link is not one brg accepts: use https, no user name or password, no shortener."
LINK_MAX = 2048  # the schema's limit for a link


def refuse_link_shape(text: str) -> str | None:
    """The schema's shape check for a link: no white space, at most `LINK_MAX` characters."""
    return NOT_A_LINK if len(text) > LINK_MAX or re.search(r"\s", text) else None


# -- linking to a risk (R25) ---------------------------------------------------------------------

MATCH_LIMIT = 3
ANOTHER_RISK = "Another risk, by ID"
NO_RISK = "No risk applies"
LINK_QUESTION = "Which risk does this belong to?"
NO_RISKS_TO_LINK = "There are no active risks to link to."
NOT_A_RISK = "That is not an active risk in this register."
REASON_QUESTION = "Reason no risk applies (one sentence)"
RISK_ID_QUESTION = "Risk ID, for example R-0001"


@dataclass(frozen=True)
class RiskChoice:
    """A risk that can be linked to: what the choice line shows. Levels are the stored text, or
    None for a risk written by hand without them; M1 has no tier to show (scoring is M2)."""

    id: RecordId
    title: str
    likelihood: str | None
    impact: str | None


def rank_matches(
    title: str, risks: Sequence[RiskChoice], limit: int = MATCH_LIMIT
) -> list[RiskChoice]:
    """The `limit` risks whose titles are closest to `title`, closest first, by the exact title
    similarity; a tie goes to the lower ID. A risk with nothing in common is still listed."""
    ranked = sorted(risks, key=lambda risk: (-similarity(title, risk.title), risk.id.number))
    return ranked[:limit]


def _words(level: str) -> str:
    return level.replace("_", " ")


def match_line(risk: RiskChoice) -> str:
    """One choice line: the ID, the title shortened, and the levels (`likelihood moderate, impact
    high`) or `tier unquantified` when the risk has none. A title with a character E410 refuses is
    left out: it came from a file, and a terminal would act on it."""
    parts = [str(risk.id)]
    if not has_unsafe(risk.title):
        parts.append(shorten(risk.title))
    if risk.likelihood is not None and risk.impact is not None:
        parts.append(f"likelihood {_words(risk.likelihood)}, impact {_words(risk.impact)}")
    else:
        parts.append("tier unquantified")
    return " \u00b7 ".join(parts)


# -- Not sure (R20) ------------------------------------------------------------------------------

NOT_SURE_QUESTIONS = (
    ("Did an audit, test, scan or review find this?", FINDING),
    ("Has it already happened?", ISSUE),
    ("Could it happen in the next year?", RISK),
)
NO_ENTRY_NEEDED = "No entry is needed. Nothing was written."


# -- what is printed after the write (R27) -------------------------------------------------------


def root_cause_summary(status: str, steps: int) -> str:
    """`root cause actionable, 2 steps`."""
    noun = "step" if steps == 1 else "steps"
    return f"root cause {_words(status)}, {steps} {noun}"
