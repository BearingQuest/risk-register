"""`computed:` is written by brg alone (R13): refused unless the context allows it."""

from decimal import Decimal

import pytest
from _records import fixture_text, tree
from pydantic import ValidationError

from bearing_register.core.ids import RecordType
from bearing_register.schema.common import Tier
from bearing_register.schema.risk import ALLOW_COMPUTED, ComputedBlock, Risk

MINIMAL = fixture_text("minimal", RecordType.RISK)
BLOCK = """computed:
  tier: high
  tier_basis: "Median annual loss above the high threshold."
  loss:
    inherent:
      p10: 1000
      p50: 50000
      p90: 900000.25
      mean: 120000
    current:
      p50: 20000
    target:
      mean: 5000.5
  engine_version: "1.0.0"
  seed: 42
"""


def validate(text: str, **kwargs: object) -> Risk:
    return Risk.model_validate(tree(text), **kwargs)  # type: ignore[arg-type]


def computed_errors(text: str, **kwargs: object) -> list[tuple[tuple[int | str, ...], str]]:
    with pytest.raises(ValidationError) as caught:
        validate(text, **kwargs)
    return [(error["loc"], error["type"]) for error in caught.value.errors()]


def test_a_computed_block_is_refused_with_no_context_at_all() -> None:
    assert computed_errors(MINIMAL + BLOCK) == [(("computed",), "computed")]


def test_computed_null_is_refused_too() -> None:
    assert computed_errors(MINIMAL + "computed: null\n") == [(("computed",), "computed")]
    assert computed_errors(MINIMAL + 'computed: ""\n') == [(("computed",), "computed")]
    assert computed_errors(MINIMAL + "computed: {}\n") == [(("computed",), "computed")]


@pytest.mark.parametrize(
    "context",
    [{}, {ALLOW_COMPUTED: False}, {ALLOW_COMPUTED: "true"}, {ALLOW_COMPUTED: 1}, {"other": True}],
)
def test_only_a_true_allow_computed_in_the_context_lets_it_through(
    context: dict[str, object],
) -> None:
    assert computed_errors(MINIMAL + BLOCK, context=context) == [(("computed",), "computed")]


def test_the_error_is_one_fixed_sentence_that_never_repeats_the_block() -> None:
    with pytest.raises(ValidationError) as caught:
        validate(MINIMAL + BLOCK.replace("1.0.0", "hunter2-do-not-echo"))
    (error,) = caught.value.errors()
    assert error["msg"] == "computed values are written by brg, not by hand"
    assert "hunter2" not in str(error["msg"])


def test_with_allow_computed_a_well_formed_block_is_accepted_as_exact_decimals() -> None:
    risk = validate(MINIMAL + BLOCK, context={ALLOW_COMPUTED: True})
    block = risk.computed
    assert block is not None
    assert block.tier == Tier.HIGH
    assert block.loss is not None
    assert block.loss.inherent is not None
    assert block.loss.inherent.p90 == Decimal("900000.25")
    assert type(block.loss.inherent.p90) is Decimal
    assert block.loss.target is not None
    assert block.loss.target.mean == Decimal("5000.5")
    assert block.seed == 42
    assert block.engine_version == "1.0.0"


def test_with_allow_computed_the_block_is_still_strict() -> None:
    context = {ALLOW_COMPUTED: True}
    bad_field = BLOCK + "  colour: red\n"
    assert computed_errors(MINIMAL + bad_field, context=context) == [
        (("computed", "colour"), "extra_forbidden")
    ]
    negative = BLOCK.replace("p50: 50000", "p50: -1")
    assert computed_errors(MINIMAL + negative, context=context) == [
        (("computed", "loss", "inherent", "p50"), "bad_decimal")
    ]
    assert computed_errors(
        MINIMAL + BLOCK.replace("tier: high", "tier: extreme"), context=context
    ) == [(("computed", "tier"), "bad_choice")]


def test_seed_is_a_whole_number_from_0_to_2_to_the_63_minus_1() -> None:
    context = {ALLOW_COMPUTED: True}
    for good in ("0", str(2**63 - 1)):
        assert validate(MINIMAL + BLOCK.replace("seed: 42", f"seed: {good}"), context=context)
    for bad, kind in (("-1", "bad_int"), (str(2**63), "int_range"), ("007", "bad_int")):
        found = computed_errors(
            MINIMAL + BLOCK.replace("seed: 42", f"seed: {bad}"), context=context
        )
        assert found == [(("computed", "seed"), kind)]


def test_a_block_validated_on_its_own_is_gated_too() -> None:
    inner = tree("tier: high\n")
    with pytest.raises(ValidationError) as caught:
        ComputedBlock.model_validate(inner)
    assert [error["type"] for error in caught.value.errors()] == ["computed"]
    assert ComputedBlock.model_validate(inner, context={ALLOW_COMPUTED: True}).tier == Tier.HIGH


def test_the_computed_field_exists_only_on_risks() -> None:
    from bearing_register.schema.acceptance import Acceptance
    from bearing_register.schema.control import Control
    from bearing_register.schema.finding import Finding
    from bearing_register.schema.issue import Issue

    for model in (Issue, Finding, Control, Acceptance):
        assert "computed" not in model.model_fields
    assert "computed" in Risk.model_fields


def test_a_native_none_for_computed_is_refused_too() -> None:
    # From a file `computed: null` arrives as text and the block's own gate refuses it; a
    # Python None skips the block, so the field itself has to refuse it.
    data = dict(tree(MINIMAL))  # type: ignore[call-overload]
    for value in (None, {}):
        with pytest.raises(ValidationError) as caught:
            Risk.model_validate({**data, "computed": value})
        assert [(e["loc"], e["type"]) for e in caught.value.errors()] == [
            (("computed",), "computed")
        ]
    assert Risk.model_validate({**data, "computed": None}, context={ALLOW_COMPUTED: True})


def test_engine_version_is_a_title_of_1_to_200_characters() -> None:
    context = {ALLOW_COMPUTED: True}
    for good in ("1", "a" * 200):
        text = MINIMAL + BLOCK.replace('engine_version: "1.0.0"', f'engine_version: "{good}"')
        assert validate(text, context=context).computed.engine_version == good  # type: ignore[union-attr]
    for bad, kind in (("a" * 201, "too_long"), ("", "too_short")):
        text = MINIMAL + BLOCK.replace('engine_version: "1.0.0"', f'engine_version: "{bad}"')
        assert computed_errors(text, context=context) == [(("computed", "engine_version"), kind)]
    plain = MINIMAL + BLOCK.replace('engine_version: "1.0.0"', "engine_version: 1.0")
    assert computed_errors(plain, context=context) == [
        (("computed", "engine_version"), "ambiguous_plain")
    ]
