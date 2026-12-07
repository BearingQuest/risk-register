"""The fixed likelihood and impact scales: anchors, derived bands, boundaries, refusals."""

import ast
import itertools
from decimal import Decimal
from pathlib import Path

import pytest

from bearing_register.core import scales
from bearing_register.core.scales import (
    IMPACT_CAP_FACTOR,
    LIKELIHOOD_BANDS,
    LIKELIHOOD_CAP,
    Level,
    check_edges,
    classify,
    impact_bands,
    impact_cap,
    impact_level,
    likelihood_level,
)
from bearing_register.errors import InputError, ScaleError

D = Decimal
# The PRD's sample edges (PRD 6): $100K, $1M, $5M.
E1, E2, E3 = D(100_000), D(1_000_000), D(5_000_000)
BANDS = impact_bands(E1, E2, E3)

VL, L, M, H, VH = (
    Level.VERY_LOW,
    Level.LOW,
    Level.MODERATE,
    Level.HIGH,
    Level.VERY_HIGH,
)


def test_the_likelihood_anchors_are_the_prds_table() -> None:
    assert [(band.level, band.lower, band.upper) for band in LIKELIHOOD_BANDS] == [
        (VL, D(0), D("0.05")),
        (L, D("0.05"), D("0.2")),
        (M, D("0.2"), D("0.5")),
        (H, D("0.5"), D("0.9")),
        (VH, D("0.9"), None),
    ]


@pytest.mark.parametrize(
    ("events", "level"),
    [
        ("0", VL),
        ("0.0499", VL),
        ("0.05", L),  # a lower end is included
        ("0.1999", L),
        ("0.2", M),
        ("0.4999", M),
        ("0.5", H),
        ("0.8999", H),
        ("0.9", VH),
        ("2.99", VH),
        ("3", VH),
        ("3.1", VH),  # the 3 a year cap does not refuse or demote a higher rate
        ("250", VH),
    ],
)
def test_likelihood_boundaries_include_the_lower_end(events: str, level: Level) -> None:
    assert likelihood_level(D(events)) is level


def test_the_impact_bands_follow_the_prds_edges() -> None:
    assert [(band.level, band.lower, band.upper) for band in BANDS] == [
        (VL, D(0), D(10_000)),
        (L, D(10_000), E1),
        (M, E1, E2),
        (H, E2, E3),
        (VH, E3, None),
    ]


@pytest.mark.parametrize(
    ("loss", "level"),
    [
        ("0", VL),
        ("9999.99", VL),
        ("10000", L),  # E1/10 is included in low
        ("99999.99", L),
        ("100000", M),  # E1 is moderate, not low
        ("999999.99", M),
        ("1000000", H),
        ("4999999.99", H),
        ("5000000", VH),  # E3 is very high
        ("5000000.01", VH),
        ("50000000", VH),  # 10 x E3: the cap is not a limit
        ("55000000", VH),  # 11 x E3
        ("999999999999999", VH),
    ],
)
def test_impact_boundaries_include_the_lower_end(loss: str, level: Level) -> None:
    assert impact_level(D(loss), BANDS) is level


def test_the_top_bands_are_open_and_the_caps_are_kept_for_m2() -> None:
    assert LIKELIHOOD_BANDS[-1].upper is None
    assert BANDS[-1].upper is None
    assert D(3) == LIKELIHOOD_CAP
    assert D(10) == IMPACT_CAP_FACTOR
    assert impact_cap(E3) == D(50_000_000)


def test_zero_is_very_low_and_a_negative_value_is_refused() -> None:
    assert likelihood_level(D(0)) is VL
    assert impact_level(D(0), BANDS) is VL
    for value in ("-0.01", "-1", "-100000"):
        with pytest.raises(ScaleError):
            likelihood_level(D(value))
        with pytest.raises(ScaleError):
            impact_level(D(value), BANDS)


@pytest.mark.parametrize("value", [D("NaN"), D("Infinity"), D("-Infinity"), 0.5, 5, "0.5", None])
def test_a_value_that_is_not_a_finite_decimal_is_refused(value: object) -> None:
    with pytest.raises(ScaleError):
        classify(value, LIKELIHOOD_BANDS)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "edges",
    [
        (D(0), D(1), D(2)),  # E1 must be positive
        (D(-1), D(1), D(2)),
        (D(5), D(5), D(9)),  # not strictly increasing
        (D(5), D(9), D(9)),
        (D(9), D(5), D(1)),
        (D(1), D(3), D(2)),
        (D("NaN"), D(1), D(2)),
        (D(1), D(2), D("Infinity")),
        (1, 2, 3),
        (0.1, 1.0, 5.0),
    ],
)
def test_edges_that_are_not_positive_and_strictly_increasing_are_refused(
    edges: tuple[Decimal, Decimal, Decimal],
) -> None:
    with pytest.raises(ScaleError):
        impact_bands(*edges)
    with pytest.raises(ScaleError):
        check_edges(*edges)


def test_a_scale_error_is_an_input_error_and_never_repeats_the_value() -> None:
    with pytest.raises(InputError) as caught:
        impact_bands(D("123456"), D("123456"), D("123456"))
    assert "123456" not in str(caught.value)


def test_a_one_dollar_edge_scales_exactly() -> None:
    bands = impact_bands(D("0.3"), D("0.7"), D("1.1"))
    assert bands[0].upper == D("0.03")  # E1/10 with no binary rounding
    assert impact_level(D("0.03"), bands) is L
    assert impact_level(D("0.029999"), bands) is VL


def test_the_bands_are_contiguous_and_start_at_zero() -> None:
    for bands in (LIKELIHOOD_BANDS, BANDS):
        assert bands[0].lower == 0
        for below, above in itertools.pairwise(bands):
            assert below.upper == above.lower
        assert [band.level for band in bands] == list(Level)


def test_no_float_is_used_in_the_scales_module() -> None:
    tree = ast.parse(Path(scales.__file__).read_text(encoding="utf-8"))
    floats = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, float)
    ]
    names = [node for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id == "float"]
    assert floats == []
    assert names == []
