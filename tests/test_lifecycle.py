"""The status gate table (R40): what each status and condition requires, and that the table and
docs/fields.md agree with the models."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, get_args

import pytest
from _records import MODELS
from pydantic import BaseModel

from bearing_register.core import lifecycle
from bearing_register.core.ids import RecordType
from bearing_register.core.lifecycle import field_name, missing

FIELDS_MD = Path(__file__).parent.parent / "docs" / "fields.md"
RISK, ISSUE, FINDING = RecordType.RISK, RecordType.ISSUE, RecordType.FINDING
ALL_STATUSES = [
    (record_type, status)
    for record_type, tiers in lifecycle.TIERS.items()
    for tier in tiers
    for status in tier
]


def lacks(record_type: RecordType, status: str, data: dict[str, Any] | None = None) -> list[str]:
    return [field_name(item.path) for item in missing(record_type, status, data or {})]


def every_path(*, with_terms: bool = True) -> Iterator[tuple[RecordType, str]]:
    for record_type, gates in lifecycle.GATES.items():
        for needs in gates.values():
            for need in needs:
                yield from ((record_type, path) for path in need.paths)
    for record_type, needs in lifecycle.ALWAYS.items():
        for need in needs:
            yield from ((record_type, path) for path in need.paths)
    for condition in lifecycle.CONDITIONS:
        yield from ((condition.record_type, path) for path in condition.needs.paths)
        if with_terms:
            yield from ((condition.record_type, term.path) for term in condition.when)


def inner_model(annotation: object) -> type[BaseModel] | None:
    """The record model inside an annotation such as `Items[Milestone] | None`."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    for argument in get_args(annotation):
        found = inner_model(argument)
        if found is not None:
            return found
    return None


# -- the table names real fields ---------------------------------------------------------------


@pytest.mark.parametrize(("record_type", "path"), sorted(set(every_path()), key=str))
def test_every_gate_field_names_a_model_field(record_type: RecordType, path: str) -> None:
    model: type[BaseModel] | None = MODELS[record_type]
    steps = path.split(".")
    for position, step in enumerate(steps):
        assert model is not None, f"{path}: {step} is below a field that is not a block"
        name = step.removesuffix("[]")
        assert name in model.model_fields, f"{record_type.name} has no field {name} ({path})"
        if position < len(steps) - 1:
            model = inner_model(model.model_fields[name].annotation)


def test_every_status_of_every_type_is_a_status_the_models_have() -> None:
    for record_type, status in ALL_STATUSES:
        members = MODELS[record_type].model_fields["status"].annotation
        assert status in {member.value for member in members}, (record_type, status)  # type: ignore[union-attr]
    for record_type, model in MODELS.items():
        values = {member.value for member in model.model_fields["status"].annotation}  # type: ignore[union-attr]
        assert values == {status for tier in lifecycle.TIERS[record_type] for status in tier}


def required_when_in_fields_md() -> dict[tuple[str, str], str]:
    rows = {}
    for line in FIELDS_MD.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip("|").split(" | ")]
        if len(cells) >= 4 and cells[1].startswith("`"):
            rows[(cells[0], cells[1].strip("`"))] = cells[3]
    return rows


def test_no_gate_path_is_optional_in_fields_md() -> None:
    rows = required_when_in_fields_md()
    for record_type, path in set(every_path(with_terms=False)):
        shown = rows[(record_type.name.title(), path)]
        assert shown != "optional", f"{record_type.name} {path} shows optional in fields.md"


# -- what each status requires ----------------------------------------------------------------


def test_a_later_status_needs_every_earlier_gate() -> None:
    assert lacks(RISK, "identified") == []
    assert lacks(RISK, "assessing") == ["category"]
    gates = ["category", "current_control_baseline", "response.kind", "response.rationale"]
    for status in ("active", "accepted", "monitored"):
        assert lacks(RISK, status) == gates, status


def test_a_status_the_type_does_not_have_is_refused() -> None:
    with pytest.raises(ValueError, match="no status"):
        lacks(ISSUE, "active")


def test_an_unassessed_risk_can_be_closed() -> None:
    assert lacks(RISK, "closed", {"title": "x", "category": None}) == []


def test_an_unassessed_risk_can_be_superseded_with_superseded_by() -> None:
    assert lacks(RISK, "superseded", {"category": None, "superseded_by": object()}) == []
    assert lacks(RISK, "superseded", {"category": None}) == ["superseded_by"]


@pytest.mark.parametrize("record_type", list(RecordType))
def test_superseded_needs_superseded_by_on_every_type(record_type: RecordType) -> None:
    data = {"no_risk_reason": "x"}
    assert lacks(record_type, "superseded", data) == ["superseded_by"]
    assert lacks(record_type, "superseded", {**data, "superseded_by": object()}) == []


@pytest.mark.parametrize("record_type", list(RecordType))
def test_terminal_statuses_inherit_nothing(record_type: RecordType) -> None:
    """Closed asks for nothing of the record on its own; superseded asks only for superseded_by."""
    data = {"no_risk_reason": "x"}
    assert lacks(record_type, "closed", data) == []
    assert lacks(record_type, "superseded", data) == ["superseded_by"]


@pytest.mark.parametrize("record_type", [RecordType.CONTROL, RecordType.ACCEPTANCE])
def test_the_other_types_have_no_field_gate_before_superseded(record_type: RecordType) -> None:
    for tier in lifecycle.TIERS[record_type][:-1]:
        for status in tier:
            assert lacks(record_type, status) == [], status


# -- R25 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("record_type", [ISSUE, FINDING])
@pytest.mark.parametrize("status", ["open", "closed", "superseded"])
def test_an_issue_or_finding_needs_a_risk_or_a_reason_at_every_status(
    record_type: RecordType, status: str
) -> None:
    extra = ["superseded_by"] if status == "superseded" else []
    data: dict[str, Any] = {"found_by": "other"}
    assert lacks(record_type, status, data) == [*extra, "risks"]
    assert lacks(record_type, status, {**data, "risks": ("x",)}) == extra
    assert lacks(record_type, status, {**data, "no_risk_reason": "x"}) == extra
    both = {**data, "risks": ("x",), "no_risk_reason": "x"}
    assert lacks(record_type, status, both) == extra


def test_an_empty_risk_list_is_not_a_risk() -> None:
    assert lacks(ISSUE, "open", {"risks": (), "no_risk_reason": None}) == ["risks"]


# -- conditions --------------------------------------------------------------------------------


def test_a_scanner_finding_needs_its_scanner_id() -> None:
    data = {"found_by": "scanner", "no_risk_reason": "x"}
    assert lacks(FINDING, "open", data) == ["scanner_finding_id"]
    assert lacks(FINDING, "open", {**data, "scanner_finding_id": "SC-1"}) == []
    assert lacks(FINDING, "open", {**data, "found_by": "internal_audit"}) == []


def test_a_condition_applies_at_any_status() -> None:
    data = {"response": {"kind": "transfer"}}
    for status in ("identified", "active", "closed", "superseded"):
        found = missing(RISK, status, data)
        assert [(field_name(i.path), i.because) for i in found if i.because == "condition"] == [
            ("response.transfer", "condition")
        ], status


def test_transfer_needs_details() -> None:
    assert lacks(RISK, "identified", {"response": {"kind": "transfer"}}) == ["response.transfer"]
    done = {"response": {"kind": "transfer", "transfer": "Insurer"}}
    assert lacks(RISK, "identified", done) == []


def test_a_contingency_needs_a_trigger() -> None:
    assert lacks(RISK, "identified", {"response": {"contingency": "Reset"}}) == ["response.trigger"]
    assert lacks(RISK, "identified", {"response": {"contingency": "Reset", "trigger": "x"}}) == []


TARGET = ["assessment.target_residual.likelihood", "assessment.target_residual.impact"]


def test_a_planned_treatment_needs_a_target_residual() -> None:
    assert lacks(RISK, "identified", {"treatment": {"actions": None}}) == TARGET
    assert lacks(RISK, "identified", {"response": {"kind": "avoid"}}) == []
    block: dict[str, Any] = {"likelihood": "low", "impact": "low"}
    planned = {"treatment": {}, "assessment": {"target_residual": block}}
    assert lacks(RISK, "identified", planned) == []
    empty = {"treatment": {}, "assessment": {"target_residual": {"likelihood": "low"}}}
    assert lacks(RISK, "identified", empty) == ["assessment.target_residual.impact"]


def test_mitigate_without_actions_owner_or_milestones_is_missing() -> None:
    mitigate: dict[str, Any] = {"response": {"kind": "mitigate"}}
    assert lacks(RISK, "identified", mitigate) == [*TARGET, "treatment.actions"]
    block = {"likelihood": "low", "impact": "low"}
    target = {"assessment": {"target_residual": block}}
    bare = {**mitigate, **target, "treatment": {"actions": ({"owner": None, "milestones": ()},)}}
    assert lacks(RISK, "identified", bare) == [
        "treatment.actions[0].owner",
        "treatment.actions[0].milestones",
    ]
    action = {"owner": "it", "milestones": ({"due_on": "2027-01-01"},)}
    two = {**mitigate, **target, "treatment": {"actions": (action, {"owner": "it"})}}
    assert lacks(RISK, "identified", two) == ["treatment.actions[1].milestones"]
    whole = {**mitigate, **target, "treatment": {"actions": (action,)}}
    assert lacks(RISK, "identified", whole) == []


def test_field_names_write_list_positions_in_brackets() -> None:
    assert field_name(("treatment", "actions", 0, "owner")) == "treatment.actions[0].owner"
    assert field_name(("category",)) == "category"


# -- the sequence half of R40: which status moves are allowed (BRG-E202) -------------------------

CONTROL, ACCEPTANCE = RecordType.CONTROL, RecordType.ACCEPTANCE
TERMINAL = ("closed", "superseded")
# Written out by hand, not derived from TIERS, so the rule and the table are checked against a
# second statement of the same decision (the 1 Dec answer in docs/plans/m1.md).
EXPECTED_MOVES: dict[RecordType, dict[str, set[str]]] = {
    RISK: {
        "identified": {"assessing", *TERMINAL},
        "assessing": {"active", *TERMINAL},
        "active": {"accepted", "monitored", *TERMINAL},
        "accepted": {"active", *TERMINAL},
        "monitored": {"active", *TERMINAL},
        "closed": set(),
        "superseded": set(),
    },
    ISSUE: {"open": set(TERMINAL), "closed": set(), "superseded": set()},
    FINDING: {"open": set(TERMINAL), "closed": set(), "superseded": set()},
    CONTROL: {
        "planned": {"active", *TERMINAL},
        "active": set(TERMINAL),
        "closed": set(),
        "superseded": set(),
    },
    ACCEPTANCE: {"active": set(TERMINAL), "closed": set(), "superseded": set()},
}


def test_the_expected_table_names_every_status_of_every_type() -> None:
    assert {record_type: set(moves) for record_type, moves in EXPECTED_MOVES.items()} == {
        record_type: {status for tier in tiers for status in tier}
        for record_type, tiers in lifecycle.TIERS.items()
    }


@pytest.mark.parametrize(
    ("record_type", "before", "after"),
    [
        (record_type, before, after)
        for record_type, moves in EXPECTED_MOVES.items()
        for before in moves
        for after in moves
    ],
)
def test_every_pair_of_statuses_is_allowed_exactly_as_the_table_says(
    record_type: RecordType, before: str, after: str
) -> None:
    expected = before == after or after in EXPECTED_MOVES[record_type][before]
    assert lifecycle.allowed(record_type, before, after) is expected


@pytest.mark.parametrize("record_type", list(EXPECTED_MOVES))
def test_closed_cannot_become_superseded(record_type: RecordType) -> None:
    assert not lifecycle.allowed(record_type, "closed", "superseded")


@pytest.mark.parametrize("record_type", list(EXPECTED_MOVES))
def test_superseded_cannot_become_closed(record_type: RecordType) -> None:
    assert not lifecycle.allowed(record_type, "superseded", "closed")


@pytest.mark.parametrize(("record_type", "status"), ALL_STATUSES)
def test_nothing_leaves_a_terminal_status_and_staying_put_is_not_a_move(
    record_type: RecordType, status: str
) -> None:
    assert lifecycle.allowed(record_type, status, status)
    if status in TERMINAL:
        for other in EXPECTED_MOVES[record_type]:
            assert lifecycle.allowed(record_type, status, other) is (other == status)


def test_a_risk_goes_back_to_active_from_accepted_or_monitored_only() -> None:
    assert lifecycle.allowed(RISK, "accepted", "active")
    assert lifecycle.allowed(RISK, "monitored", "active")
    for before in ("identified", "assessing"):
        assert not lifecycle.allowed(RISK, "active", before)
    assert not lifecycle.allowed(RISK, "accepted", "monitored")
    assert not lifecycle.allowed(RISK, "monitored", "accepted")
    assert not lifecycle.allowed(RISK, "accepted", "assessing")


def test_a_step_cannot_skip_a_tier() -> None:
    assert not lifecycle.allowed(RISK, "identified", "active")
    assert not lifecycle.allowed(RISK, "identified", "accepted")
    assert not lifecycle.allowed(RISK, "assessing", "accepted")
    assert lifecycle.allowed(CONTROL, "planned", "active")


def test_a_status_the_type_does_not_have_is_an_error_not_a_move() -> None:
    with pytest.raises(ValueError, match="no status"):
        lifecycle.allowed(ISSUE, "open", "accepted")
    with pytest.raises(ValueError, match="no status"):
        lifecycle.allowed(ISSUE, "planned", "closed")


def test_every_back_move_names_statuses_the_type_has() -> None:
    for record_type, moves in lifecycle.BACK.items():
        statuses = {status for tier in lifecycle.TIERS[record_type] for status in tier}
        for before, afters in moves.items():
            assert {before, *afters} <= statuses


# -- `moves`: what `brg edit` offers, from the merge-base status ------------------------------


@pytest.mark.parametrize(
    ("record_type", "base"),
    [(record_type, base) for record_type, table in EXPECTED_MOVES.items() for base in table],
)
def test_moves_are_exactly_the_allowed_statuses_other_than_the_one_it_starts_from(
    record_type: RecordType, base: str
) -> None:
    offered = lifecycle.moves(record_type, base, base)
    assert set(offered) == EXPECTED_MOVES[record_type][base]
    assert base not in offered


def test_moves_come_in_lifecycle_order() -> None:
    assert lifecycle.moves(RISK, "identified", "identified") == (
        "assessing",
        "closed",
        "superseded",
    )
    assert lifecycle.moves(RISK, "active", "active") == (
        "accepted",
        "monitored",
        "closed",
        "superseded",
    )
    assert lifecycle.moves(RISK, "accepted", "accepted") == ("active", "closed", "superseded")


def test_moves_are_judged_from_the_merge_base_and_leave_out_the_files_own_status() -> None:
    # The file already moved identified to assessing on this branch: from the merge-base, active
    # is two steps away, and assessing is where the file already is.
    assert lifecycle.moves(RISK, "identified", "assessing") == ("closed", "superseded")
    # Judged from the file's status it would have offered active.
    assert "active" in lifecycle.moves(RISK, "assessing", "assessing")


def test_nothing_is_offered_from_a_terminal_status() -> None:
    for record_type, table in EXPECTED_MOVES.items():
        for terminal in TERMINAL:
            if terminal in table:
                assert lifecycle.moves(record_type, terminal, terminal) == ()


def test_moves_refuse_a_status_the_type_does_not_have() -> None:
    with pytest.raises(ValueError, match="has no status"):
        lifecycle.moves(ISSUE, "active", "open")
