"""Load a whole register: every record file, validated, with problems instead of exceptions.

`load_register` reads through `open_register` (the only way in to the files), parses each
file with the strict loader and validates it against its folder's model. A bad file never
raises: it becomes a `Problem` with a rule code, the file's path, the field path and the
line. Messages are fixed sentences. They never repeat a value from the file, and the
field path never repeats a field name the record format doesn't define.

Only a register folder that can't be opened raises (`RegisterFsError`), because there is no
file to blame.
"""

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from bearing_register.core.ids import RecordType
from bearing_register.errors import InputError, RecordFileError, RegisterFsError
from bearing_register.registerfs import open_register
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.common import plain_tree
from bearing_register.schema.control import Control
from bearing_register.schema.finding import Finding
from bearing_register.schema.issue import Issue
from bearing_register.schema.risk import Risk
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

_CODE_BY_ERROR_TYPE = {
    "extra_forbidden": EXTRA_FIELD,
    "computed": COMPUTED_VALUE,
    "ambiguous_plain": AMBIGUOUS_VALUE,
}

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
    }
)
_FIXED_MESSAGES = {
    "missing": "a required field is missing",
    "extra_forbidden": "this field is not part of the record format",
    "model_type": "this must be a block of field names and values",
    "dict_type": "this must be a block of field names and values",
    "tuple_type": "this must be a list",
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
    """Records and problems, both in a stable order: record type, path, then line and code."""

    records: tuple[LoadedRecord, ...]
    problems: tuple[Problem, ...]


_ORDER = {record_type: index for index, record_type in enumerate(RecordType)}


def load_register(root: Path) -> RegisterLoad:
    records: list[LoadedRecord] = []
    problems: list[tuple[RecordType, Problem]] = []
    with open_register(root) as register:
        for record_type in RecordType:
            for entry in register.scan(record_type):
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
                found = _validate(record_type, path, data)
                if isinstance(found, LoadedRecord):
                    records.append(found)
                else:
                    problems.extend((record_type, problem) for problem in found)
    records.sort(key=lambda loaded: (_ORDER[loaded.record_type], loaded.path))
    problems.sort(key=lambda item: (_ORDER[item[0]], item[1].path, item[1].line or 0, item[1].code))
    return RegisterLoad(tuple(records), tuple(problem for _, problem in problems))


_FILE_MESSAGES = {
    BAD_FILE_NAME: _BAD_FILE_NAME_MESSAGE,
    "BRG-E004": "the file isn't a regular file inside the register, or is too large",
    UNREADABLE: _UNREADABLE_MESSAGE,
}


def _file_problem(code: str, path: str, line: int | None, message: str = "") -> Problem:
    return Problem(code, path, "", line, message or _FILE_MESSAGES.get(code, _UNREADABLE_MESSAGE))


def _validate(record_type: RecordType, path: str, data: bytes) -> LoadedRecord | list[Problem]:
    try:
        root = load_mapping(data)
    except RecordFileError as error:
        return [_file_problem(error.code, path, error.line, str(error))]
    try:
        record = MODELS[record_type].model_validate(plain_tree(root))
    except ValidationError as error:
        return [_problem(path, root, detail) for detail in error.errors(include_url=False)]
    return LoadedRecord(record_type, path, record)


def _problem(path: str, root: Mapping, detail: ErrorDetails) -> Problem:
    error_type = detail["type"]
    code = _CODE_BY_ERROR_TYPE.get(error_type, SCHEMA_FAILURE)
    line, field = locate(root, detail["loc"], error_type)
    if error_type in _OWN_TYPES:
        message = detail["msg"]
    else:
        message = _FIXED_MESSAGES.get(error_type, _DEFAULT_MESSAGE)
    return Problem(code, path, field, line, message)


def locate(root: Mapping, loc: tuple[int | str, ...], error_type: str) -> tuple[int, str]:
    """The line and field path for a pydantic error location.

    Walks the loader's node tree beside the location. Pydantic also puts non-field
    segments in a location (union and function tags such as `function-before[...]`), so a
    segment that isn't a key of the current mapping or an index of the current list is
    skipped. The line is the deepest key found, else the nearest ancestor's. The field
    path keeps only declared fields and list positions: the unknown key of an
    `extra_forbidden` error sets the line but is left out of the path.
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
                    field += f".{segment}" if field else segment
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
