"""What is wrong with a piece of text: characters a reader can't see, phrases that read as
instructions to an AI tool, and personal data (R66, R71).

Pure and standard library only: no file is read here (the phrase list is passed in) and nothing is
fetched (R67). Every function answers a yes or no, or finds URLs; none returns the text it matched
beyond the URLs, because a lint message never repeats a value.
"""

import re
import unicodedata
from collections.abc import Collection
from functools import cache

# Characters a reader can't see or that change what the text looks like. The categories do most
# of the work (a later Unicode version adds characters to Cf, Co and Cn, never takes them away).
# The named ranges are listed as well, so that a character moving to another category can't quietly
# shrink the set. tests/test_text_safety.py checks every one of them.
UNSAFE_CATEGORIES = frozenset({"Cf", "Co", "Cn", "Cs", "Zl", "Zp"})
ALLOWED_CONTROLS = frozenset("\t\n\r")
NAMED_RANGES: tuple[tuple[int, int], ...] = (
    (0x0085, 0x0085),  # NEL, a line break to YAML
    (0x115F, 0x1160),  # Hangul fillers
    (0x200B, 0x200D),  # zero width space, non-joiner, joiner
    (0x2028, 0x2029),  # line and paragraph separators
    (0x202A, 0x202E),  # bidi embeddings and overrides
    (0x2060, 0x2060),  # word joiner
    (0x2066, 0x2069),  # bidi isolates
    (0x2800, 0x2800),  # braille blank
    (0x3164, 0x3164),  # Hangul filler
    (0xFEFF, 0xFEFF),  # zero width no-break space
    (0xFFA0, 0xFFA0),  # halfwidth Hangul filler
    (0xE0000, 0xE007F),  # tag characters
    (0xE0100, 0xE01EF),  # supplementary variation selectors
)
_ASCII_UNSAFE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def is_unsafe_char(char: str) -> bool:
    """True for a character E410 refuses: an invisible, bidi, line-separator, private-use,
    unassigned or surrogate character, or a control character other than tab, LF and CR."""
    code = ord(char)
    if any(low <= code <= high for low, high in NAMED_RANGES):
        return True
    category = unicodedata.category(char)
    if category == "Cc":
        return char not in ALLOWED_CONTROLS
    return category in UNSAFE_CATEGORIES


def has_unsafe(text: str) -> bool:
    if text.isascii():
        return _ASCII_UNSAFE.search(text) is not None
    return any(is_unsafe_char(char) for char in text)


# -- instruction-like phrases (W411) -------------------------------------------------------------

_SPACES = re.compile(r"\s+")


def normalise(text: str) -> str:
    """The form phrases are matched in: NFKC, case-folded, NFKC again (a fold can leave a character
    that normalises further), with each run of white space as one space."""
    folded = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", text).casefold())
    return _SPACES.sub(" ", folded).strip()


def parse_phrase_list(text: str) -> frozenset[str]:
    """The phrases in a list file: one per line, blank lines and `#` comments skipped."""
    lines = (line.strip() for line in text.splitlines())
    return frozenset(line for line in lines if line and not line.startswith("#"))


@cache
def _phrase_pattern(phrases: frozenset[str]) -> re.Pattern[str] | None:
    words = sorted({normalise(phrase) for phrase in phrases} - {""}, key=len, reverse=True)
    if not words:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(word) for word in words) + r")(?!\w)")


def has_phrase(text: str, phrases: Collection[str]) -> bool:
    """True when `text` holds one of `phrases` as whole words, ignoring case, compatibility forms
    of letters (fullwidth, ligatures) and how white space is laid out."""
    pattern = _phrase_pattern(frozenset(phrases))
    return pattern is not None and pattern.search(normalise(text)) is not None


# -- personal data (W420) ------------------------------------------------------------------------
# Conservative on purpose: each pattern wants a shape that a date, a record ID, an amount or a
# version number doesn't have (an `@`, separators between digit groups, hyphens), and a pattern
# that misses a number is better than one that flags a register full of figures.

_EMAIL = re.compile(r"(?<![\w.%+-])[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[^\W\d_]{2,}(?![\w-])")
# International: a plus, a country code of one to three digits, a separator, then more digit
# groups. The digit count (8 to 15) is checked after the match.
_INTERNATIONAL = re.compile(r"(?<![\w+])\+[0-9]{1,3}[ .()-]+[0-9](?:[ .()-]*[0-9]){5,12}(?![0-9])")
# North American: three, three and four digits with separators, the area code possibly in brackets.
_NORTH_AMERICAN = re.compile(
    r"(?<![\w$.,/-])(?:\([0-9]{3}\)[ .-]?|[0-9]{3}[ .-])[0-9]{3}[ .-][0-9]{4}(?![\w-]|[.,][0-9])"
)
# A US social security number with its hyphens, without the area, group and serial numbers that
# are never issued.
_SSN = re.compile(
    r"(?<![\w-])(?!000|666|9[0-9]{2})[0-9]{3}-(?!00)[0-9]{2}-(?!0000)[0-9]{4}(?![\w-])"
)
# A UK National Insurance number: two letters from the allowed set, six digits, a letter A to D.
_NINO = re.compile(
    r"(?<!\w)(?!BG|GB|KN|NK|NT|TN|ZZ)[A-CEGHJ-PR-TW-Z][A-CEGHJ-NPR-TW-Z]"
    r" ?[0-9]{2} ?[0-9]{2} ?[0-9]{2} ?[A-D](?!\w)"
)


def has_personal_data(text: str) -> bool:
    """True when `text` holds an email address, a phone number or an ID number, as above."""
    text = unicodedata.normalize("NFKC", text)
    if _EMAIL.search(text) or _NORTH_AMERICAN.search(text) or _SSN.search(text):
        return True
    if _NINO.search(text):
        return True
    return any(
        8 <= sum(char.isdigit() for char in match.group()) <= 15
        for match in _INTERNATIONAL.finditer(text)
    )


# -- URLs in free text ---------------------------------------------------------------------------

_URL = re.compile(r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"]+")
_CLOSERS = {")": "(", "]": "[", "}": "{"}
_TRAILING_PUNCTUATION = ".,;:!?'"


def _end_of_url(run: str) -> str:
    """A run up to white space, without what the sentence around it added: a full stop, a comma or
    the like at the end, and a closing bracket that has no opening one in the run (a link ending
    `_(note)` keeps its bracket; `(see https://example.org/a)` does not)."""
    while run:
        last = run[-1]
        unmatched = last in _CLOSERS and run.count(last) > run.count(_CLOSERS[last])
        if last not in _TRAILING_PUNCTUATION and not unmatched:
            break
        run = run[:-1]
    return run


def find_urls(text: str) -> list[str]:
    """Every `scheme://` run in `text`, in order. Not found: a link with no `//` (`javascript:x`)
    and a bare host (`www.example.org`). Nothing is fetched (R67)."""
    found = (_end_of_url(match.group()) for match in _URL.finditer(text))
    return [url for url in found if not url.endswith("://")]
