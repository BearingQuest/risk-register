"""The rules that compare records with each other and with the config.

Each is a check: it takes the loaded register and yields findings. They run on the records that
loaded; a file that failed to load has its own finding from `load_register`. A finding names the
file, the line of the field and the field path, never a value (see report.py).
"""

from collections.abc import Iterable, Iterator

from pydantic import BaseModel

from bearing_register.core.ids import RecordId, parse_id
from bearing_register.core.slug import parse_record_filename
from bearing_register.lint.examples import (
    RISK,
    RISK_PATH,
    RISK_TWO,
    RISK_TWO_PATH,
    risk_with,
    roles_with,
)
from bearing_register.lint.registry import rule
from bearing_register.lint.report import Finding
from bearing_register.register import LoadedRecord, RegisterLoad, locate

type Loc = tuple[str | int, ...]


def _walk(value: object, loc: Loc = ()) -> Iterator[tuple[Loc, object]]:
    """Every field value of a record with its location: nested models and lists are entered."""
    if isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _walk(getattr(value, name), (*loc, name))
    elif isinstance(value, tuple):
        for position, item in enumerate(value):
            yield from _walk(item, (*loc, position))
    else:
        yield loc, value


def _finding(code: str, loaded: LoadedRecord, loc: Loc) -> Finding:
    line, field = locate(loaded.tree, loc, "")
    return Finding(code, loaded.path, line, field)


@rule(
    "BRG-E104",
    area="setup",
    title="File name's ID differs from the ID inside",
    why="The ID in the file name differs from the ID in the file, at {field}.",
    fix="Rename the file, or change the id, so the two agree.",
    passing={RISK_PATH: RISK},
    failing={"risks/R-0002-stolen-password.yaml": RISK},
)
def file_name_matches_id(register: RegisterLoad) -> Iterable[Finding]:
    for loaded in register.records:
        named = parse_id(parse_record_filename(loaded.path.rsplit("/", 1)[-1])[0])
        if named != loaded.record.id:
            yield _finding("BRG-E104", loaded, ("id",))


@rule(
    "BRG-E111",
    area="setup",
    title="Reference to a record that doesn't exist",
    why="The reference at {field} names a record that isn't in the register. A record whose "
    "file failed to load counts as present, so a broken file gives its own error and not "
    "one of these.",
    fix="Correct the ID, or add the record it names.",
    passing={RISK_PATH: risk_with("related:\n  - R-0002\n"), RISK_TWO_PATH: RISK_TWO},
    failing={RISK_PATH: risk_with("related:\n  - R-0099\n")},
)
def references_exist(register: RegisterLoad) -> Iterable[Finding]:
    known = register.file_ids | {loaded.record.id for loaded in register.records}
    for loaded in register.records:
        for loc, value in _walk(loaded.record):
            if isinstance(value, RecordId) and loc != ("id",) and value not in known:
                yield _finding("BRG-E111", loaded, loc)


@rule(
    "BRG-E006",
    area="setup",
    title="Owning role not in roles.yaml",
    why="The owning role at {field} isn't defined in roles.yaml. The check is skipped when "
    "roles.yaml is absent (it is optional in M1) and when it is invalid (BRG-E005 reports that).",
    fix="Use a role defined in roles.yaml, or add the role there.",
    passing={"roles.yaml": roles_with("security"), RISK_PATH: RISK},
    failing={"roles.yaml": roles_with("finance"), RISK_PATH: RISK},
)
def owners_are_roles(register: RegisterLoad) -> Iterable[Finding]:
    if register.roles is None:
        return
    for loaded in register.records:
        for loc, value in _walk(loaded.record):
            if loc[-1] == "owner" and isinstance(value, str) and value not in register.roles.roles:
                yield _finding("BRG-E006", loaded, loc)
