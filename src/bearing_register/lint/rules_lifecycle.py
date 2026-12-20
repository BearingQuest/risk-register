"""The status gates and the required sequence (R40).

BRG-E200 applies the gate table in `core/lifecycle.py` to each loaded record. BRG-E201 checks the
steps a status needs that are not a field of the record itself: an accepted risk has an active
acceptance, a record is not superseded by itself. Both run on the records that loaded; a file that
failed to load has its own finding from `load_register`. A finding names the file, the line and the
field path, never a value (see report.py).
"""

from collections.abc import Iterable

from bearing_register.core.ids import RecordType
from bearing_register.core.lifecycle import Loc, field_name, missing
from bearing_register.lint.examples import (
    ACCEPTANCE,
    ACCEPTANCE_PATH,
    ACCEPTED_RISK,
    ISSUE,
    ISSUE_PATH,
    RISK,
    RISK_PATH,
    risk_with,
)
from bearing_register.lint.registry import Variant, rule
from bearing_register.lint.report import Finding
from bearing_register.register import RegisterLoad
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.risk import Risk
from bearing_register.yamlio.loader import Mapping, Node, Sequence


def line_of(tree: Mapping, path: Loc) -> int:
    """The line of the deepest part of `path` the file has; the top of the file if none."""
    node: Node = tree
    line = tree.line
    for step in path:
        if isinstance(node, Mapping) and isinstance(step, str) and step in node.entries:
            line = node.key_lines[step]
            node = node.entries[step]
        elif isinstance(node, Sequence) and isinstance(step, int) and 0 <= step < len(node.items):
            node = node.items[step]
            line = node.line
        else:
            break
    return line


@rule(
    "BRG-E200",
    area="lifecycle",
    title="Field the record's status requires is missing",
    why="The record requires {field}, and it is missing.",
    detail="Each status asks for the fields of the steps before it: a risk needs a category from "
    "`assessing`, and a current control baseline and a response from `active`. `closed` and "
    "`superseded` can follow any status and ask for nothing earlier; `superseded` needs "
    "`superseded_by`. An issue or finding needs `risks` or `no_risk_reason` at every status. "
    "`docs/fields.md` shows when each field is required. Where a status asks for the field, "
    "setting the status back to the step the record has reached also clears the finding.",
    fix="Add the field named.",
    passing={RISK_PATH: RISK},
    failing={RISK_PATH: RISK.replace("status: identified", "status: assessing")},
    variants={
        "condition": Variant(
            why="Another field's value requires {field}, and it is missing.",
            fix="Add the field named, or change the field that requires it.",
            failing={RISK_PATH: risk_with("response:\n  kind: transfer\n")},
        )
    },
)
def required_fields_present(register: RegisterLoad) -> Iterable[Finding]:
    for loaded in register.records:
        data = loaded.record.model_dump()
        for item in missing(loaded.record_type, loaded.record.status.value, data):
            yield Finding(
                "BRG-E200",
                loaded.path,
                line_of(loaded.tree, item.path),
                field_name(item.path),
                "condition" if item.because == "condition" else "",
            )


@rule(
    "BRG-E201",
    area="lifecycle",
    title="Status needs an earlier step",
    why="The risk is accepted, but no active acceptance record names it.",
    detail="Only an acceptance at status `active` counts: a `closed` or `superseded` one does not. "
    "The check is skipped while an acceptance file failed to load, because its status can't be "
    "seen and the loader reports that file.",
    fix="Add an active acceptance that names the risk, or set the risk's status back to `active`.",
    passing={RISK_PATH: ACCEPTED_RISK, ACCEPTANCE_PATH: ACCEPTANCE},
    failing={RISK_PATH: ACCEPTED_RISK},
    variants={
        "self": Variant(
            why="The record is superseded by itself, at {field}.",
            fix="Name the record that replaces this one in `superseded_by`.",
            failing={
                ISSUE_PATH: ISSUE.replace("status: open", "status: superseded")
                + "superseded_by: I-0001\n"
            },
        )
    },
)
def status_has_its_earlier_step(register: RegisterLoad) -> Iterable[Finding]:
    loaded_ids = {loaded.record.id for loaded in register.records}
    active = {
        loaded.record.risk
        for loaded in register.records
        if isinstance(loaded.record, Acceptance) and loaded.record.status.value == "active"
    }
    unreadable = any(
        file_id.prefix == RecordType.ACCEPTANCE.prefix and file_id not in loaded_ids
        for file_id in register.file_ids
    )
    for loaded in register.records:
        record = loaded.record
        status = record.status.value
        if (
            isinstance(record, Risk)
            and status == "accepted"
            and record.id not in active
            and not unreadable
        ):
            yield Finding("BRG-E201", loaded.path, line_of(loaded.tree, ("status",)), "status")
        if status == "superseded" and record.superseded_by == record.id:
            yield Finding(
                "BRG-E201",
                loaded.path,
                line_of(loaded.tree, ("superseded_by",)),
                "superseded_by",
                "self",
            )
