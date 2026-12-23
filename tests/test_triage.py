"""`core/triage.py`: the menu, the gap check (R17) and the choice lines (R16)."""

from decimal import Decimal

import pytest

from bearing_register.core import triage
from bearing_register.core.scales import LIKELIHOOD_BANDS, impact_bands

SAMPLE_EDGES = (Decimal(100000), Decimal(1000000), Decimal(5000000))


def test_the_menu_has_the_four_choices_with_their_one_line_definitions() -> None:
    assert triage.menu_options() == [
        "Risk: something that could go wrong",
        "Issue: something that has already gone wrong",
        "Finding: a problem an audit, test or review found",
        "Not sure: answer a few yes/no questions instead",
    ]
    assert (triage.RISK, triage.ISSUE, triage.FINDING, triage.NOT_SURE) == (0, 1, 2, 3)


@pytest.mark.parametrize(
    "title",
    [
        "Lack of backups for the payroll database",
        "lack of backups",
        "LACK OF BACKUPS",
        "Lack   of\tbackups",
        "No backups of the payroll database",
        "no backups",
        "No, nobody reviews access",
        "Missing patches on the build servers",
        "missing",
        '"No backups" of payroll',
        "(Missing patches)",
        "Absence of a disaster recovery plan",
        "Insufficient logging on the admin console",
        "Inadequate vendor review",
        "Without MFA, admins can be phished",
        "\uff2e\uff4f backups",  # fullwidth "No": NFKC makes it a plain word
    ],
)
def test_a_title_that_starts_like_a_gap_is_caught(title: str) -> None:
    assert triage.sounds_like_gap(title)


@pytest.mark.parametrize(
    "title",
    [
        "Notification delays hide an outage",
        "Nobody reviews access",
        "Nominal controls fail silently",
        "No-one can restore the backups",
        "Missingno crashes the importer",
        "Lacking MFA lets an attacker in",
        "Lack",
        "Lack off",
        "Attacker signs in with a stolen password",
        "Database backups fail without anyone noticing",
        "There is no backup",
        "A lack of backups",
        "Failure to patch lets an attacker in",
        "Unable to restore from backup",
        "",
        "   ",
    ],
)
def test_a_title_that_only_contains_a_gap_word_is_not(title: str) -> None:
    assert not triage.sounds_like_gap(title)


def test_the_gap_offer_has_the_prd_words_and_two_choices() -> None:
    assert triage.GAP_QUESTION == "This sounds like a finding. Keep as risk, or switch?"
    assert triage.GAP_HINT == (
        "A risk says what could go wrong, for example 'Attacker signs in with a stolen password'."
    )
    assert triage.GAP_OPTIONS[triage.KEEP_AS_RISK] == "Keep as a risk"
    assert len(triage.GAP_OPTIONS) == 2


def test_every_likelihood_line_shows_its_anchor() -> None:
    assert [triage.likelihood_line(band) for band in LIKELIHOOD_BANDS] == [
        "Very low: under 0.05 loss events a year",
        "Low: 0.05 to under 0.2 loss events a year",
        "Moderate: 0.2 to under 0.5 loss events a year",
        "High: 0.5 to under 0.9 loss events a year",
        "Very high: 0.9 or more loss events a year",
    ]


def test_every_impact_line_shows_its_dollar_band() -> None:
    assert [triage.impact_line(band) for band in impact_bands(*SAMPLE_EDGES)] == [
        "Very low: under $10,000 a loss",
        "Low: $10,000 to under $100,000 a loss",
        "Moderate: $100,000 to under $1,000,000 a loss",
        "High: $1,000,000 to under $5,000,000 a loss",
        "Very high: $5,000,000 or more a loss",
    ]


def test_amounts_have_no_exponent_and_no_float_noise() -> None:
    edges = (Decimal("1E+5"), Decimal("1.0E+6"), Decimal("5000000.00"))
    assert [triage.impact_line(band) for band in impact_bands(*edges)][2:] == [
        "Moderate: $100,000 to under $1,000,000 a loss",
        "High: $1,000,000 to under $5,000,000 a loss",
        "Very high: $5,000,000 or more a loss",
    ]


def test_an_amount_with_cents_shows_both_digits() -> None:
    lines = [
        triage.impact_line(band)
        for band in impact_bands(Decimal("15000.50"), Decimal(100000), Decimal(500000))
    ]
    assert lines[0] == "Very low: under $1,500.05 a loss"
    assert lines[1] == "Low: $1,500.05 to under $15,000.50 a loss"
    assert lines[2] == "Moderate: $15,000.50 to under $100,000 a loss"


def test_a_small_edge_keeps_its_decimals() -> None:
    lines = [
        triage.impact_line(band) for band in impact_bands(Decimal(5), Decimal(50), Decimal(500))
    ]
    assert lines[0] == "Very low: under $0.50 a loss"
    assert lines[1] == "Low: $0.50 to under $5 a loss"


@pytest.mark.parametrize("text", ["2020-01-01", "2026-12-21", "2099-12-31", "2028-02-29"])
def test_a_due_date_may_be_past_today_or_future(text: str) -> None:
    assert triage.refuse_due_date(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "2027-3-1",
        "27-03-31",
        "2027/03/31",
        "2027-02-30",
        "2027-13-01",
        "٢٠٢٧-٠٣-٣١",
        "tomorrow",
        " 2027-03-31",
    ],
)
def test_a_due_date_must_be_ascii_year_month_day_and_a_real_day(text: str) -> None:
    assert triage.refuse_due_date(text) == triage.NOT_A_DATE
