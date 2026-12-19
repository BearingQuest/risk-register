"""core/titles.py: normalising titles and comparing them exactly (R12)."""

from decimal import Decimal
from fractions import Fraction

import pytest

from bearing_register.core.titles import is_similar, normalise, similarity

# 20 characters each, 3 substituted: 17 of 20 match on each side, so the ratio is exactly 17/20.
FIRST = "abcdefghijklmnopqrst"
THIRD_DIFFERENT = "abcXefghijXlmnopqXst"


def test_normalise_folds_case_width_and_whitespace() -> None:
    assert normalise("  Stolen \t PASSWORD\n signs-in ") == "stolen password signs-in"
    assert normalise("\uff21\uff22\uff23\u3000\uff44\uff45\uff46") == "abc def"  # full-width
    assert normalise("Straße") == normalise("STRASSE")  # case-folding, not lower-casing
    assert normalise("\ufb01le") == "file"  # a ligature, by NFKC


def test_titles_that_differ_only_by_what_normalise_removes_are_identical() -> None:
    assert similarity("Backup  restore FAILED", "backup restore failed") == Fraction(1)


def test_the_ratio_is_exact_and_symmetric_in_a_case_worked_by_hand() -> None:
    assert similarity(FIRST, THIRD_DIFFERENT) == Fraction(17, 20)
    assert similarity(THIRD_DIFFERENT, FIRST) == Fraction(17, 20)


def test_the_threshold_is_inclusive_at_exactly_the_ratio() -> None:
    assert is_similar(FIRST, THIRD_DIFFERENT, Decimal("0.85"))
    assert not is_similar(FIRST, THIRD_DIFFERENT, Decimal("0.86"))
    assert is_similar(FIRST, THIRD_DIFFERENT, Decimal("0.50"))


def test_a_threshold_of_one_means_identical_after_normalising() -> None:
    assert is_similar("Weak  Backups", "weak backups", Decimal("1.00"))
    assert not is_similar("Weak backup", "weak backups", Decimal("1.00"))


def test_the_float_conversion_of_the_ratio_would_miss_the_boundary() -> None:
    # The reason the comparison is in fractions: Decimal(0.85) is a little below 0.85.
    assert Decimal(float("0.85")) < Decimal("0.85")
    assert Fraction(Decimal("0.85")) == Fraction(17, 20)


def test_autojunk_is_off_so_a_title_of_200_characters_is_compared_in_full() -> None:
    # 200 characters is the longest title. With difflib's default `autojunk`, the second title's
    # common characters are dropped as popular at that length and this pair matches in nothing (0);
    # compared in full the ratio is 9/32 (worked out once with autojunk off).
    first = (
        "bfgeefffadgggfgeddddadfdababdbaceaaaebeaceaagbedbfccecdaagddddcabafcfcdgfbeabecbfeagecfgaf"
        "gcecbcgbeegecfbeggggbgbgdfgbbe"
    )
    second = (
        "cbdfaageaceaebaaddabaedageabffeaeedabaegbcdbeaecegfbaeefbcaefaeaebdfedgcdedccbgbfgbaecedcf"
        "dceaaedbgcbddafageeggccfcedegdagacdffaaffcfefgdcfdfcadcbeadabgcbfbddgdabddecbgdgecfdcfdbbabb"
        "bfbadgebccabdeceec"
    )
    assert len(second) == 200
    assert similarity(first, second) == Fraction(9, 32)


def test_two_empty_titles_are_identical_and_one_empty_is_not() -> None:
    assert similarity(" ", "\t") == Fraction(1)
    assert similarity("", "x") == Fraction(0)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Attacker signs in with a stolen password", "Attacker signs in with stolen passwords"),
        ("Unpatched web server", "Unpatched web servers"),
    ],
)
def test_close_titles_are_similar_at_the_default_threshold(first: str, second: str) -> None:
    assert is_similar(first, second, Decimal("0.85"))


def test_unrelated_titles_are_not_similar_at_the_lowest_threshold() -> None:
    assert not is_similar(
        "Attacker signs in with a stolen password",
        "Backups cannot be restored after a ransomware attack",
        Decimal("0.85"),
    )
