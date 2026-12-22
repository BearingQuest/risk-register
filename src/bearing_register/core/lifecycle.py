"""The status gates (PRD 5.3, R40) as data, and the one pure function that applies them.

A gate is a set of fields a record must have once it reaches a status. Steps of the lifecycle add
up: a status needs its own fields and those of every status in an earlier tier. The last tier of a
type (`closed` and `superseded`) is terminal and inherits nothing, so any record can be closed or
superseded from any status, and `superseded` needs only `superseded_by`. Two more kinds of row
apply whatever the status: `ALWAYS` rows (R25), and `CONDITIONS`, which start to apply once a field
has a value (a mitigate response needs treatment actions).

Fields are dotted paths in the notation of `docs/fields.md`: `[]` marks a list item and means every
item. Statuses and field names are plain text here, so this module reads no schema; a test checks
that every path names a field the models have.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal

from bearing_register.core.ids import RecordType

type Loc = tuple[str | int, ...]


@dataclass(frozen=True)
class Need:
    """Fields a record must have; with `any_of`, at least one of them."""

    paths: tuple[str, ...]
    any_of: bool = False


@dataclass(frozen=True)
class Term:
    """A field has a value, or (with `equals`) has exactly that value."""

    path: str
    equals: str | None = None


@dataclass(frozen=True)
class Condition:
    """`needs` applies to `record_type` at any status when any one of `when` holds."""

    record_type: RecordType
    when: tuple[Term, ...]
    needs: Need


@dataclass(frozen=True)
class Missing:
    """A required field that isn't there, and why it is required."""

    path: Loc
    because: Literal["status", "condition"]


_SUPERSEDED = (Need(("superseded_by",)),)

# The statuses of each type in lifecycle order, one tuple per tier. Siblings share a tier.
TIERS: Mapping[RecordType, tuple[tuple[str, ...], ...]] = {
    RecordType.RISK: (
        ("identified",),
        ("assessing",),
        ("active",),
        ("accepted", "monitored"),
        ("closed", "superseded"),
    ),
    RecordType.ISSUE: (("open",), ("closed", "superseded")),
    RecordType.FINDING: (("open",), ("closed", "superseded")),
    RecordType.CONTROL: (("planned",), ("active",), ("closed", "superseded")),
    RecordType.ACCEPTANCE: (("active",), ("closed", "superseded")),
}

# The moves back to an earlier status (the 1 Dec answer in docs/plans/m1.md): a risk whose
# acceptance has expired, or that was only being monitored, is treated again. `accepted` and
# `monitored` share a tier, so a move between the two is not a step and is not allowed.
BACK: Mapping[RecordType, Mapping[str, tuple[str, ...]]] = {
    RecordType.RISK: {"accepted": ("active",), "monitored": ("active",)},
}

# What each status adds to the one before it.
GATES: Mapping[RecordType, Mapping[str, tuple[Need, ...]]] = {
    RecordType.RISK: {
        "assessing": (Need(("category",)),),
        "active": (Need(("current_control_baseline", "response.kind", "response.rationale")),),
        "superseded": _SUPERSEDED,
    },
    RecordType.ISSUE: {"superseded": _SUPERSEDED},
    RecordType.FINDING: {"superseded": _SUPERSEDED},
    RecordType.CONTROL: {"superseded": _SUPERSEDED},
    RecordType.ACCEPTANCE: {"superseded": _SUPERSEDED},
}

# R25: an issue or finding links a risk or says why none applies, at every status.
ALWAYS: Mapping[RecordType, tuple[Need, ...]] = {
    RecordType.ISSUE: (Need(("risks", "no_risk_reason"), any_of=True),),
    RecordType.FINDING: (Need(("risks", "no_risk_reason"), any_of=True),),
}

CONDITIONS: tuple[Condition, ...] = (
    Condition(
        RecordType.RISK,
        (Term("treatment"), Term("response.kind", "mitigate")),
        Need(("assessment.target_residual.likelihood", "assessment.target_residual.impact")),
    ),
    Condition(
        RecordType.RISK,
        (Term("response.kind", "mitigate"),),
        Need(("treatment.actions", "treatment.actions[].owner", "treatment.actions[].milestones")),
    ),
    Condition(RecordType.RISK, (Term("response.kind", "transfer"),), Need(("response.transfer",))),
    Condition(RecordType.RISK, (Term("response.contingency"),), Need(("response.trigger",))),
    Condition(RecordType.FINDING, (Term("found_by", "scanner"),), Need(("scanner_finding_id",))),
)


def field_name(path: Loc) -> str:
    """A location as a field path: `treatment.actions[0].owner`."""
    name = ""
    for step in path:
        if isinstance(step, int):
            name += f"[{step}]"
        else:
            name += f".{step}" if name else step
    return name


def needs_at(record_type: RecordType, status: str) -> tuple[Need, ...]:
    """The gate rows a status puts on a record: its own, and those of every earlier tier."""
    tiers = TIERS[record_type]
    gates = GATES[record_type]
    position = next((index for index, tier in enumerate(tiers) if status in tier), None)
    if position is None:
        raise ValueError(f"{record_type.name} has no status {status}")
    found: list[Need] = []
    if position < len(tiers) - 1:
        for earlier in tiers[:position]:
            for name in earlier:
                found.extend(gates.get(name, ()))
    found.extend(gates.get(status, ()))
    return tuple(found)


def allowed(record_type: RecordType, before: str, after: str) -> bool:
    """Whether a record may go from status `before` to status `after` (the sequence half of R40).

    A status that stays the same is not a move. Otherwise a record goes one tier forward, or to
    `closed` or `superseded` from any status that is not itself one of them, or back along `BACK`.
    Nothing leaves `closed` or `superseded`, not even to the other one of the two.
    """
    tiers = TIERS[record_type]
    position = {status: index for index, tier in enumerate(tiers) for status in tier}
    for status in (before, after):
        if status not in position:
            raise ValueError(f"{record_type.name} has no status {status}")
    if before == after:
        return True
    last = len(tiers) - 1
    if position[before] == last:
        return False
    return position[after] in (position[before] + 1, last) or after in BACK.get(
        record_type, {}
    ).get(before, ())


def moves(record_type: RecordType, base: str, current: str) -> tuple[str, ...]:
    """The statuses `brg edit` offers, in lifecycle order.

    `base` is the status on the default branch's merge-base, because E202 compares with that and
    not with the file as it now stands; `current` is the file's own status. Neither is offered, and
    a status is offered only if `allowed` permits the move from `base`.
    """
    return tuple(
        status
        for tier in TIERS[record_type]
        for status in tier
        if status not in (base, current) and allowed(record_type, base, status)
    )


def missing(
    record_type: RecordType, status: str, data: Mapping[str, object]
) -> tuple[Missing, ...]:
    """Every required field `data` (a record as plain nested mappings and tuples) lacks."""
    found: list[Missing] = []
    for need in (*needs_at(record_type, status), *ALWAYS.get(record_type, ())):
        found.extend(_lacks(need, data, "status"))
    for condition in CONDITIONS:
        if condition.record_type is record_type and any(
            _holds(term, data) for term in condition.when
        ):
            found.extend(_lacks(condition.needs, data, "condition"))
    return tuple(found)


def _holds(term: Term, data: Mapping[str, object]) -> bool:
    for _, value in _resolve(data, tuple(term.path.split(".")), ()):
        if value is not None and (term.equals is None or value == term.equals):
            return True
    return False


def _lacks(
    need: Need, data: Mapping[str, object], because: Literal["status", "condition"]
) -> Iterator[Missing]:
    absent = [
        path
        for text in need.paths
        for path, value in _resolve(data, tuple(text.split(".")), ())
        if not _present(value)
    ]
    if need.any_of:
        present = len(absent) < len(need.paths)
        if not present:
            yield Missing(absent[0], because)
        return
    for path in absent:
        yield Missing(path, because)


def _present(value: object) -> bool:
    return value is not None and value not in ("", (), [])


def _resolve(node: object, tokens: tuple[str, ...], where: Loc) -> Iterator[tuple[Loc, object]]:
    """The value at each place a path leads. A place that isn't there gives `None`.

    A list that is absent or empty gives nothing for the steps below it: the path of the list
    itself reports that.
    """
    if not tokens:
        yield where, node
        return
    token, rest = tokens[0], tokens[1:]
    name = token.removesuffix("[]")
    value = node.get(name) if isinstance(node, Mapping) else None
    if token.endswith("[]"):
        for position, item in enumerate(value or ()):
            yield from _resolve(item, rest, (*where, name, position))
        return
    if value is None and any(step.endswith("[]") for step in rest):
        return
    if value is None:
        yield (*where, name, *(step.removesuffix("[]") for step in rest)), None
        return
    yield from _resolve(value, rest, (*where, name))
