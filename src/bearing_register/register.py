"""Load a whole register: the config files and every record file, validated, with problems
instead of exceptions.

`load_register` reads through `open_register` (the only way in to the files), parses each
file with the strict loader and validates it against its model: a record against its
folder's model, a config file against its own. A bad file never raises: it becomes a
`Problem` with a rule code, the file's path, the field path and the line. Messages are
fixed sentences. They never repeat a value from the file, and the field path never repeats
a field name the format doesn't define or a key the file's author chose (`roles.<key>`).

The config files are read first, `bearing.yaml` before the rest, because its adopter
categories decide which category ids a record or an appetite entry may use. Config problems
come before record problems. A missing config file is not a problem in M1.

Only a register folder that can't be opened raises (`RegisterFsError`), because there is no
file to blame.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from bearing_register.core.ids import RecordType
from bearing_register.errors import InputError, RecordFileError, RegisterFsError
from bearing_register.registerfs import RegisterFs, open_register
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.common import plain_tree
from bearing_register.schema.config import (
    AppetiteConfig,
    BearingConfig,
    RolesConfig,
    adopter_category_ids,
)
from bearing_register.schema.control import Control
from bearing_register.schema.finding import Finding
from bearing_register.schema.issue import Issue
from bearing_register.schema.risk import Risk
from bearing_register.schema.taxonomy import CATEGORY_IDS
from bearing_register.yamlio.loader import Mapping, Node, Sequence, load_mapping

type AnyRecord = Risk | Issue | Finding | Control | Acceptance

MODELS: dict[RecordType, type[AnyRecord]] = {
    RecordType.RISK: Risk,
    RecordType.ISSUE: Issue,
    RecordType.FINDING: Finding,
    RecordType.CONTROL: Control,
    RecordType.ACCEPTANCE: Acceptance,
}

EXTRA_FIELD = "BRG-E102"
# BRG-E103: the file name is malformed or its ID prefix doesn't match the folder
# (docs/decisions.md, field-names row)
BAD_FILE_NAME = "BRG-E103"
COMPUTED_VALUE = "BRG-E108"
AMBIGUOUS_VALUE = "BRG-E003"
SCHEMA_FAILURE = "BRG-E100"
UNREADABLE = "BRG-E001"
# BRG-E005: a config file doesn't fit its schema. Loader and file failures keep their own
# codes (E001 to E004), as for a record. BRG-E112: an adopter category clashes with a shipped
# one, repeats, or renames an id that isn't shipped (docs/plans/m1.md).
CONFIG_FAILURE = "BRG-E005"
CATEGORY_CLASH = "BRG-E112"

_CODE_BY_ERROR_TYPE = {
    "extra_forbidden": EXTRA_FIELD,
    "computed": COMPUTED_VALUE,
    "ambiguous_plain": AMBIGUOUS_VALUE,
}
_CONFIG_CODE_BY_ERROR_TYPE = {"category_clash": CATEGORY_CLASH}

# Our own error types carry fixed sentences from schema/common.py; those are safe to show.
# Pydantic's own types get the fixed sentences below, or the default.
_OWN_TYPES = frozenset(
    {
        "not_text",
        "ambiguous_plain",
        "too_short",
        "too_long",
        "empty_list",
        "bad_bool",
        "bad_int",
        "int_range",
        "bad_date",
        "bad_choice",
        "bad_id",
        "wrong_ref_type",
        "bad_sha256",
        "bad_url",
        "bad_role",
        "bad_csf_id",
        "bad_tag",
        "bad_category",
        "bad_decimal",
        "not_supported",
        "computed",
        "bad_branch",
        "bad_threshold",
        "bad_hostname",
        "bad_user",
        "bad_team",
        "reserved_role",
        "unknown_role",
        "category_clash",
        "band_order",
    }
)
_FIXED_MESSAGES = {
    "missing": "a required field is missing",
    "extra_forbidden": "this field is not part of the record format",
    "model_type": "this must be a block of field names and values",
    "dict_type": "this must be a block of field names and values",
    "tuple_type": "this must be a list",
}
_CONFIG_MESSAGES = {
    **_FIXED_MESSAGES,
    "extra_forbidden": "this field is not part of the config file format",
}
_DEFAULT_MESSAGE = "this value doesn't fit the field"
_BAD_FILE_NAME_MESSAGE = (
    "the file name must look like R-0042-short-title.yaml, "
    "with an ID whose prefix matches the folder"
)
_UNREADABLE_MESSAGE = "the file couldn't be read"


@dataclass(frozen=True)
class Problem:
    """One thing wrong with one file. `field` is empty for a whole-file problem."""

    code: str
    path: str
    field: str
    line: int | None
    message: str


@dataclass(frozen=True)
class LoadedRecord:
    record_type: RecordType
    path: str
    record: AnyRecord


@dataclass(frozen=True)
class RegisterLoad:
    """Records, config and problems, in a stable order.

    Problems list the config files first (bearing, roles, appetite), then the records by
    record type, path, line and code. A config file that is absent or invalid is `None`.
    `checked` counts the record files scanned, loaded or not; config files are not records.
    """

    records: tuple[LoadedRecord, ...]
    problems: tuple[Problem, ...]
    bearing: BearingConfig | None = None
    roles: RolesConfig | None = None
    appetite: AppetiteConfig | None = None
    checked: int = 0


_ORDER = {record_type: index for index, record_type in enumerate(RecordType)}


def load_register(root: Path) -> RegisterLoad:
    records: list[LoadedRecord] = []
    problems: list[tuple[RecordType, Problem]] = []
    checked = 0
    with open_register(root) as register:
        bearing, config_problems = _load_config(register, "bearing.yaml", BearingConfig, None)
        context = {CATEGORY_IDS: adopter_category_ids(bearing)}
        roles, found_roles = _load_config(register, "roles.yaml", RolesConfig, None, {"roles"})
        appetite, found_appetite = _load_config(
            register, "appetite.yaml", AppetiteConfig, context, {"categories"}
        )
        config_problems += found_roles + found_appetite
        for record_type in RecordType:
            for entry in register.scan(record_type):
                checked += 1
                path = f"{record_type.folder}/{entry.name}"
                try:
                    data = register.read_record(record_type, entry.name)
                except InputError:
                    problems.append((record_type, _file_problem(BAD_FILE_NAME, path, None)))
                    continue
                except RegisterFsError as error:
                    code = error.code or UNREADABLE
                    problems.append((record_type, _file_problem(code, path, None)))
                    continue
                found = _validate(record_type, path, data, context)
                if isinstance(found, LoadedRecord):
                    records.append(found)
                else:
                    problems.extend((record_type, problem) for problem in found)
    records.sort(key=lambda loaded: (_ORDER[loaded.record_type], loaded.path))
    problems.sort(key=lambda item: (_ORDER[item[0]], item[1].path, item[1].line or 0, item[1].code))
    return RegisterLoad(
        tuple(records),
        (*config_problems, *(problem for _, problem in problems)),
        bearing,
        roles,
        appetite,
        checked,
    )


def _load_config[M: BaseModel](
    register: RegisterFs,
    name: str,
    model: type[M],
    context: dict[str, Any] | None,
    keyed: set[str] | None = None,
) -> tuple[M | None, list[Problem]]:
    """One config file: the model, or the problems that stopped it. Absent is `(None, [])`."""
    try:
        data = register.read_config(name)
    except RegisterFsError as error:
        return None, [_file_problem(error.code or UNREADABLE, name, None)]
    if data is None:
        return None, []
    try:
        root = load_mapping(data)
    except RecordFileError as error:
        return None, [_file_problem(error.code, name, error.line, str(error))]
    try:
        return model.model_validate(plain_tree(root), context=context), []
    except ValidationError as error:
        found = [
            _problem(name, root, detail, config=True, keyed=frozenset(keyed or ()))
            for detail in error.errors(include_url=False)
        ]
        return None, sorted(found, key=lambda problem: (problem.line or 0, problem.code))


_FILE_MESSAGES = {
    BAD_FILE_NAME: _BAD_FILE_NAME_MESSAGE,
    "BRG-E004": "the file isn't a regular file inside the register, or is too large",
    UNREADABLE: _UNREADABLE_MESSAGE,
}


def _file_problem(code: str, path: str, line: int | None, message: str = "") -> Problem:
    return Problem(code, path, "", line, message or _FILE_MESSAGES.get(code, _UNREADABLE_MESSAGE))


def _validate(
    record_type: RecordType, path: str, data: bytes, context: dict[str, Any]
) -> LoadedRecord | list[Problem]:
    try:
        root = load_mapping(data)
    except RecordFileError as error:
        return [_file_problem(error.code, path, error.line, str(error))]
    try:
        record = MODELS[record_type].model_validate(plain_tree(root), context=context)
    except ValidationError as error:
        return [_problem(path, root, detail) for detail in error.errors(include_url=False)]
    return LoadedRecord(record_type, path, record)


def _problem(
    path: str,
    root: Mapping,
    detail: ErrorDetails,
    *,
    config: bool = False,
    keyed: frozenset[str] = frozenset(),
) -> Problem:
    error_type = detail["type"]
    if config:
        code = _CONFIG_CODE_BY_ERROR_TYPE.get(error_type, CONFIG_FAILURE)
        messages = _CONFIG_MESSAGES
    else:
        code = _CODE_BY_ERROR_TYPE.get(error_type, SCHEMA_FAILURE)
        messages = _FIXED_MESSAGES
    line, field = locate(root, detail["loc"], error_type, keyed)
    if error_type in _OWN_TYPES:
        message = detail["msg"]
    else:
        message = messages.get(error_type, _DEFAULT_MESSAGE)
    return Problem(code, path, field, line, message)


def locate(
    root: Mapping,
    loc: tuple[int | str, ...],
    error_type: str,
    keyed: frozenset[str] = frozenset(),
) -> tuple[int, str]:
    """The line and field path for a pydantic error location.

    Walks the loader's node tree beside the location. Pydantic also puts non-field
    segments in a location (union and function tags such as `function-before[...]`), so a
    segment that isn't a key of the current mapping or an index of the current list is
    skipped. The line is the deepest key found, else the nearest ancestor's. The field
    path keeps only declared fields and list positions: the unknown key of an
    `extra_forbidden` error sets the line but is left out of the path. Where a mapping's
    keys are chosen by the file's author (the field paths in `keyed`), the key shows as
    `<key>` in the path, so a value the author typed is never repeated.
    """
    node: Node = root
    line = root.line
    field = ""
    last = len(loc) - 1
    for position, segment in enumerate(loc):
        if isinstance(node, Mapping) and isinstance(segment, str):
            if segment in node.entries:
                line = node.key_lines[segment]
                node = node.entries[segment]
                if error_type != "extra_forbidden" or position != last:
                    name = "<key>" if field in keyed else segment
                    field += f".{name}" if field else name
            elif error_type == "missing" and position == last:
                field += f".{segment}" if field else segment
        elif (
            isinstance(node, Sequence)
            and isinstance(segment, int)
            and 0 <= segment < len(node.items)
        ):
            node = node.items[segment]
            line = node.line
            field += f"[{segment}]"
    return line, field
