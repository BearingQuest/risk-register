"""Titles that are close to each other (R12): the comparison behind BRG-W120.

A title is normalised (NFKC, case-folded, whitespace collapsed) and compared with the standard
library's `difflib`. The ratio is worked out exactly, as a fraction, and compared with the
threshold as a fraction: a `float` 0.85 is a little below 0.85, so a ratio of exactly 17/20 would
miss it. `autojunk` is off: it starts to drop characters from sequences of 200 or more, which is
the longest a title can be. Standard library only; nothing here sees a file.
"""

import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher
from fractions import Fraction


def normalise(title: str) -> str:
    """NFKC, case-folded, with every run of whitespace turned into one space."""
    return " ".join(unicodedata.normalize("NFKC", title).casefold().split())


def similarity(first: str, second: str) -> Fraction:
    """How alike two titles are, from 0 to 1, after normalising both: 2 * matched / total."""
    a, b = normalise(first), normalise(second)
    total = len(a) + len(b)
    if total == 0:
        return Fraction(1)
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    return Fraction(2 * matched, total)


def is_similar(first: str, second: str, threshold: Decimal) -> bool:
    """Whether the similarity is at or above `threshold`."""
    return similarity(first, second) >= Fraction(threshold)
