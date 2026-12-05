"""The five record models: required fields, enums, refs, bounds and the strict text rules."""

import pytest
from _records import CANARY, MODELS, drop, fixture_text, parse, replace
from pydantic import BaseModel, ValidationError

from bearing_register.core.ids import RecordType
from bearing_register.schema.risk import ComputedBlock

REQUIRED = {
    RecordType.RISK: {
        "id",
        "type",
        "status",
        "title",
        "what_could_happen",
        "owner",
        "likelihood",
        "impact",
        "horizon_months",
        "created",
    },
    RecordType.ISSUE: {
        "id",
        "status",
        "title",
        "what_happened",
        "occurred_on",
        "owner",
        "created",
    },
    RecordType.FINDING: {
        "id",
        "status",
        "title",
        "what_was_found",
        "found_by",
        "found_on",
        "owner",
        "created",
    },
    RecordType.CONTROL: {"id", "status", "title", "what_it_does", "owner", "created"},
    RecordType.ACCEPTANCE: {
        "id",
        "status",
        "risk",
        "rationale",
        "decided_on",
        "expires_on",
        "created",
    },
}
OPTIONAL = {
    RecordType.RISK: {
        "category",
        "objective",
        "scope",
        "assumptions",
        "confidence",
        "current_control_baseline",
        "fair",
        "assessment",
        "response",
        "treatment",
        "parent",
        "related",
        "triggers",
        "evidence",
        "precedents",
        "dpia",
        "soa",
        "affected_assets",
        "vendor_dependency",
        "non_financial_impact",
        "csf_refs",
        "tags",
        "ai_system",
        "aiia",
        "lifecycle_stage",
        "last_reviewed_on",
        "superseded_by",
        "computed",
    },
    RecordType.ISSUE: {
        "risks",
        "no_risk_reason",
        "root_cause",
        "fix_by",
        "ticket_url",
        "superseded_by",
    },
    RecordType.FINDING: {
        "scanner_finding_id",
        "risks",
        "no_risk_reason",
        "root_cause",
        "fix_by",
        "ticket_url",
        "superseded_by",
    },
    RecordType.CONTROL: {"risks", "csf_refs", "superseded_by"},
    RecordType.ACCEPTANCE: {"deviation_type", "supersedes", "superseded_by"},
}
ALL_TYPES = list(RecordType)


def errors(record_type: RecordType, text: str) -> list[tuple[tuple[int | str, ...], str]]:
    with pytest.raises(ValidationError) as caught:
        parse(record_type, text)
    found = caught.value.errors(include_input=False)
    # An unknown key is in the error's location; register.py leaves it out of its problems.
    assert CANARY not in str([(error["type"], error["msg"]) for error in found])
    return [(error["loc"], error["type"]) for error in found]


def one_error(record_type: RecordType, text: str) -> tuple[tuple[int | str, ...], str]:
    (found,) = errors(record_type, text)
    return found


def model_of(record_type: RecordType) -> type[BaseModel]:
    return MODELS[record_type]


# -- what is required and what is not ------------------------------------------------------------


@pytest.mark.parametrize("record_type", ALL_TYPES)
def test_the_required_and_optional_fields_are_exactly_the_settled_ones(
    record_type: RecordType,
) -> None:
    fields = model_of(record_type).model_fields
    assert {name for name, field in fields.items() if field.is_required()} == REQUIRED[record_type]
    assert {name for name, field in fields.items() if not field.is_required()} == OPTIONAL[
        record_type
    ]


@pytest.mark.parametrize("record_type", ALL_TYPES)
def test_the_minimal_and_full_fixtures_validate(record_type: RecordType) -> None:
    assert isinstance(
        parse(record_type, fixture_text("minimal", record_type)), model_of(record_type)
    )
    assert isinstance(parse(record_type, fixture_text("full", record_type)), model_of(record_type))


@pytest.mark.parametrize(
    ("record_type", "field"),
    [(record_type, field) for record_type in ALL_TYPES for field in sorted(REQUIRED[record_type])],
)
def test_a_missing_required_field_is_one_missing_error(record_type: RecordType, field: str) -> None:
    text = drop(fixture_text("minimal", record_type), field)
    assert one_error(record_type, text) == ((field,), "missing")


@pytest.mark.parametrize("record_type", ALL_TYPES)
def test_an_unknown_field_is_refused(record_type: RecordType) -> None:
    text = fixture_text("minimal", record_type) + "colour: red\n"
    assert one_error(record_type, text) == (("colour",), "extra_forbidden")


@pytest.mark.parametrize("record_type", ALL_TYPES)
def test_a_record_is_frozen(record_type: RecordType) -> None:
    record = parse(record_type, fixture_text("minimal", record_type))
    with pytest.raises(ValidationError):
        record.title = "other"  # type: ignore[attr-defined]


# -- ids and refs -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("record_type", "wrong_id"),
    [
        (RecordType.RISK, "I-0001"),
        (RecordType.ISSUE, "R-0001"),
        (RecordType.FINDING, "C-0001"),
        (RecordType.CONTROL, "F-0001"),
        (RecordType.ACCEPTANCE, "R-0001"),
    ],
)
def test_the_id_prefix_must_match_the_record_type(record_type: RecordType, wrong_id: str) -> None:
    text = replace(fixture_text("minimal", record_type), "id", wrong_id)
    assert one_error(record_type, text) == (("id",), "wrong_ref_type")


def test_issue_and_finding_risks_take_risk_refs_only() -> None:
    for record_type in (RecordType.ISSUE, RecordType.FINDING):
        minimal = fixture_text("minimal", record_type)
        assert parse(record_type, minimal + "risks: [R-0001, R-0002]\n")
        assert one_error(record_type, minimal + "risks: [C-0001]\n") == (
            ("risks", 0),
            "wrong_ref_type",
        )
        assert one_error(record_type, minimal + "risks: [R-0001, A-0001]\n") == (
            ("risks", 1),
            "wrong_ref_type",
        )


def test_risks_lists_hold_one_to_100_entries_when_present() -> None:
    for record_type in (RecordType.ISSUE, RecordType.FINDING, RecordType.CONTROL):
        minimal = fixture_text("minimal", record_type)
        assert one_error(record_type, minimal + "risks: []\n") == (("risks",), "empty_list")
        many = ", ".join(f"R-{n:04d}" for n in range(1, 101))
        assert parse(record_type, minimal + f"risks: [{many}]\n")
        too_many = ", ".join(f"R-{n:04d}" for n in range(1, 102))
        assert one_error(record_type, minimal + f"risks: [{too_many}]\n") == (
            ("risks",),
            "too_long",
        )


def test_a_single_risk_field_refuses_a_list_and_a_control_ref() -> None:
    minimal = fixture_text("minimal", RecordType.ACCEPTANCE)
    assert one_error(RecordType.ACCEPTANCE, replace(minimal, "risk", "C-0001")) == (
        ("risk",),
        "wrong_ref_type",
    )
    assert one_error(RecordType.ACCEPTANCE, replace(minimal, "risk", "[R-0001]")) == (
        ("risk",),
        "not_text",
    )


@pytest.mark.parametrize(
    ("record_type", "field", "wrong"),
    [
        (RecordType.RISK, "superseded_by", "I-0002"),
        (RecordType.ISSUE, "superseded_by", "R-0002"),
        (RecordType.FINDING, "superseded_by", "I-0002"),
        (RecordType.CONTROL, "superseded_by", "R-0002"),
        (RecordType.ACCEPTANCE, "superseded_by", "R-0002"),
        (RecordType.ACCEPTANCE, "supersedes", "C-0002"),
    ],
)
def test_superseded_by_and_supersedes_keep_to_their_own_type(
    record_type: RecordType, field: str, wrong: str
) -> None:
    minimal = fixture_text("minimal", record_type)
    assert one_error(record_type, minimal + f"{field}: {wrong}\n") == (
        (field,),
        "wrong_ref_type",
    )


# -- choices ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("record_type", "good", "bad"),
    [
        (
            RecordType.RISK,
            ["identified", "assessing", "active", "accepted", "monitored", "closed", "superseded"],
            ["open", "Active", "draft"],
        ),
        (RecordType.ISSUE, ["open", "closed", "superseded"], ["active", "accepted"]),
        (RecordType.FINDING, ["open", "closed", "superseded"], ["planned", "identified"]),
        (
            RecordType.CONTROL,
            ["planned", "active", "closed", "superseded"],
            ["open", "accepted"],
        ),
        (RecordType.ACCEPTANCE, ["active", "closed", "superseded"], ["planned", "open"]),
    ],
)
def test_each_record_type_has_its_own_status_set(
    record_type: RecordType, good: list[str], bad: list[str]
) -> None:
    minimal = fixture_text("minimal", record_type)
    for word in good:
        assert parse(record_type, replace(minimal, "status", word))
    for word in bad:
        assert one_error(record_type, replace(minimal, "status", word)) == (
            ("status",),
            "bad_choice",
        )


def test_risk_type_accepts_threat_and_says_opportunity_isnt_supported_yet() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    assert parse(RecordType.RISK, replace(minimal, "type", "threat"))
    with pytest.raises(ValidationError) as caught:
        parse(RecordType.RISK, replace(minimal, "type", "opportunity"))
    (error,) = caught.value.errors()
    assert error["loc"] == ("type",)
    assert error["type"] == "not_supported"
    assert error["msg"] == "opportunity risks aren't supported yet"
    assert one_error(RecordType.RISK, replace(minimal, "type", "hazard")) == (
        ("type",),
        "bad_choice",
    )


def test_deviation_type_is_one_of_three_words() -> None:
    minimal = fixture_text("minimal", RecordType.ACCEPTANCE)
    for word in ("risk_adjustment", "operational_requirement", "false_positive"):
        assert parse(RecordType.ACCEPTANCE, minimal + f"deviation_type: {word}\n")
    for bad in ("other", "false-positive", "waiver", "Risk_Adjustment"):
        assert one_error(RecordType.ACCEPTANCE, minimal + f"deviation_type: {bad}\n") == (
            ("deviation_type",),
            "bad_choice",
        )


def test_found_by_and_root_cause_status_are_closed_sets() -> None:
    minimal = fixture_text("minimal", RecordType.FINDING)
    for word in (
        "external_audit",
        "internal_audit",
        "penetration_test",
        "scanner",
        "access_review",
        "other",
    ):
        assert parse(RecordType.FINDING, replace(minimal, "found_by", word))
    assert one_error(RecordType.FINDING, replace(minimal, "found_by", "audit")) == (
        ("found_by",),
        "bad_choice",
    )
    for word in ("actionable", "step_limit", "follow_up"):
        assert parse(RecordType.FINDING, minimal + f"root_cause:\n  status: {word}\n")
    assert one_error(RecordType.FINDING, minimal + "root_cause:\n  status: done\n") == (
        ("root_cause", "status"),
        "bad_choice",
    )


def test_confidence_and_response_kind_are_closed_sets() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    for word in ("low", "medium", "high"):
        assert parse(RecordType.RISK, minimal + f"confidence: {word}\n")
    assert one_error(RecordType.RISK, minimal + "confidence: certain\n") == (
        ("confidence",),
        "bad_choice",
    )
    for word in ("accept", "avoid", "mitigate", "transfer", "share"):
        assert parse(RecordType.RISK, minimal + f"response:\n  kind: {word}\n")
    assert one_error(RecordType.RISK, minimal + "response:\n  kind: ignore\n") == (
        ("response", "kind"),
        "bad_choice",
    )


# -- bounds and strict text -----------------------------------------------------------------


def test_horizon_months_is_a_whole_number_from_1_to_120() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    for good in ("1", "12", "120"):
        assert parse(RecordType.RISK, replace(minimal, "horizon_months", good))
    for bad, kind in (
        ("0", "int_range"),
        ("121", "int_range"),
        ("012", "bad_int"),
        ("1.5", "bad_int"),
    ):
        assert one_error(RecordType.RISK, replace(minimal, "horizon_months", bad)) == (
            ("horizon_months",),
            kind,
        )


@pytest.mark.parametrize("record_type", ALL_TYPES)
def test_an_unquoted_ambiguous_owner_or_title_is_refused_not_retyped(
    record_type: RecordType,
) -> None:
    minimal = fixture_text("minimal", record_type)
    if "owner" in REQUIRED[record_type]:
        assert one_error(record_type, replace(minimal, "owner", "no")) == (
            ("owner",),
            "ambiguous_plain",
        )
        assert parse(record_type, replace(minimal, "owner", '"no"'))
    if "title" in REQUIRED[record_type]:
        assert one_error(record_type, replace(minimal, "title", "2026-12-04")) == (
            ("title",),
            "ambiguous_plain",
        )


def test_title_and_text_bounds_apply_to_the_models() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    assert parse(RecordType.RISK, replace(minimal, "title", f'"{"a" * 200}"'))
    assert one_error(RecordType.RISK, replace(minimal, "title", f'"{"a" * 201}"')) == (
        ("title",),
        "too_long",
    )
    assert parse(RecordType.RISK, replace(minimal, "what_could_happen", f'"{"a" * 4000}"'))
    assert one_error(RecordType.RISK, replace(minimal, "what_could_happen", f'"{"a" * 4001}"')) == (
        ("what_could_happen",),
        "too_long",
    )


def test_dates_are_iso_text_and_real_calendar_dates() -> None:
    minimal = fixture_text("minimal", RecordType.ISSUE)
    assert one_error(RecordType.ISSUE, replace(minimal, "occurred_on", "2026-02-30")) == (
        ("occurred_on",),
        "bad_date",
    )
    assert one_error(RecordType.ISSUE, replace(minimal, "created", "12/04/2026")) == (
        ("created",),
        "bad_date",
    )


def test_a_bad_value_never_appears_in_the_error() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    for field in ("likelihood", "impact", "status", "created", "horizon_months", "id"):
        found = errors(RecordType.RISK, replace(minimal, field, CANARY))
        assert len(found) == 1
    unknown = errors(RecordType.RISK, minimal + f"{CANARY}: x\n")
    assert [kind for _, kind in unknown] == ["extra_forbidden"]


# -- nested blocks -----------------------------------------------------------------------------


def test_nested_required_fields_are_enforced_inside_their_block() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    assert one_error(RecordType.RISK, minimal + "evidence:\n  - collected_on: 2026-12-01\n") == (
        ("evidence", 0, "url"),
        "missing",
    )
    assert one_error(RecordType.RISK, minimal + "evidence:\n  - url: https://example.com/e\n") == (
        ("evidence", 0, "collected_on"),
        "missing",
    )
    assert one_error(
        RecordType.RISK, minimal + "treatment:\n  actions:\n    - owner: security\n"
    ) == (("treatment", "actions", 0, "description"), "missing")
    found = errors(
        RecordType.RISK,
        minimal + 'treatment:\n  actions:\n    - description: "x"\n      milestones:\n'
        '        - description: "y"\n',
    )
    assert found == [(("treatment", "actions", 0, "milestones", 0, "due_on"), "missing")]


def test_an_unknown_field_inside_a_nested_block_is_refused() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    assert one_error(RecordType.RISK, minimal + "response:\n  colour: red\n") == (
        ("response", "colour"),
        "extra_forbidden",
    )
    assert one_error(RecordType.RISK, minimal + "assessment:\n  current_residual: {}\n") == (
        ("assessment", "current_residual"),
        "extra_forbidden",
    )


def test_fair_inputs_are_non_negative_decimal_text() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    ok = minimal + "fair:\n  magnitude_usd:\n    maximum: 1500000.5\n"
    risk = parse(RecordType.RISK, ok)
    assert str(risk.fair.magnitude_usd.maximum) == "1500000.5"  # type: ignore[attr-defined]
    bad = minimal + "fair:\n  magnitude_usd:\n    maximum: -1\n"
    assert one_error(RecordType.RISK, bad) == (
        ("fair", "magnitude_usd", "maximum"),
        "bad_decimal",
    )


def test_the_r33_override_is_a_human_field_outside_computed() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    text = (
        minimal
        + 'non_financial_impact:\n  raised_tier: high\n  reason: "Exposure could harm people."\n'
    )
    risk = parse(RecordType.RISK, text)
    assert risk.non_financial_impact.raised_tier == "high"  # type: ignore[attr-defined]
    assert one_error(
        RecordType.RISK, minimal + "non_financial_impact:\n  raised_tier: extreme\n"
    ) == (("non_financial_impact", "raised_tier"), "bad_choice")
    assert "raised_tier" not in ComputedBlock.model_fields


def test_evidence_collected_by_is_a_role_never_a_person_s_name() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    head = "evidence:\n  - url: https://example.com/e\n    collected_on: 2026-12-01\n"

    def collected_by(value: str) -> str:
        return minimal + head + f"    collected_by: {value}\n"

    risk = parse(RecordType.RISK, collected_by("security"))
    assert risk.evidence[0].collected_by == "security"  # type: ignore[attr-defined]
    assert parse(RecordType.RISK, collected_by("a" * 64))
    where = (("evidence", 0, "collected_by"), "bad_role")
    for bad in ("a" * 65, '"Ada Lovelace"', '"Security team"', '"security@example.com"'):
        assert one_error(RecordType.RISK, collected_by(bad)) == where, bad
    # unquoted `no`, `null` and `y` would be retyped by another YAML tool; quoted they are text
    for word in ("no", "null", "y"):
        assert one_error(RecordType.RISK, collected_by(word)) == (
            ("evidence", 0, "collected_by"),
            "ambiguous_plain",
        )
    assert parse(RecordType.RISK, collected_by('"no"'))


def test_affected_assets_items_are_titles_of_1_to_200_characters() -> None:
    minimal = fixture_text("minimal", RecordType.RISK)
    ok = minimal + f'affected_assets:\n  - "{"a" * 200}"\n  - "Admin console"\n'
    assert len(parse(RecordType.RISK, ok).affected_assets) == 2  # type: ignore[attr-defined]
    too_long = minimal + f'affected_assets:\n  - "Admin console"\n  - "{"a" * 201}"\n'
    assert one_error(RecordType.RISK, too_long) == (("affected_assets", 1), "too_long")
    empty = minimal + 'affected_assets:\n  - ""\n'
    assert one_error(RecordType.RISK, empty) == (("affected_assets", 0), "too_short")
    ambiguous = minimal + "affected_assets:\n  - no\n"
    assert one_error(RecordType.RISK, ambiguous) == (("affected_assets", 0), "ambiguous_plain")
