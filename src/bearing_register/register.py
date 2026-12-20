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

A record folder that is a symlink is a BRG-E004 problem at the folder, not an error. Only a
register folder that can't be opened raises (`RegisterFsError`), because there is no file to
blame.
"""

from contextlib import suppress
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from bearing_register.core.baseline import Baseline
from bearing_register.core.ids import RecordId, RecordType, parse_id
from bearing_register.core.slug import parse_record_filename
from bearing_register.errors import InputError, RecordFileError, RegisterFsError
from bearing_register.registerfs import CONFIG_FILES, UNSAFE_FILE, RegisterFs, open_register
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.common import plain_tree
from bearing_register.schema.config import (
    AppetiteConfig,
    BearingConfig,
    EvidenceDomains,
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

# The config mappings whose keys the file's author chooses; a field path shows them as `<key>`.
CONFIG_KEYED: dict[str, frozenset[str]] = {
    "roles.yaml": frozenset({"roles"}),
    "appetite.yaml": frozenset({"categories"}),
}


@dataclass(frozen=True)
class Parsed[M: BaseModel]:
    """One file's bytes after the strict loader and its model: the node tree (kept even when the
    model refuses the file, for lines and E410) and the model or the refusal."""

    root: Mapping
    result: M | ValidationError


def parse_file[M: BaseModel](
    model: type[M], data: bytes, context: dict[str, Any] | None = None
) -> Parsed[M]:
    """The one path from a file's bytes to its model, for records and config files alike.

    Raises `RecordFileError` when the YAML itself is refused. A model's refusal is returned, not
    raised, because the caller still needs the tree. `load_register` and the emitter's round-trip
    tests both come through here, so a test can't pass on a path the register doesn't use.
    """
    root = load_mapping(data)
    try:
        return Parsed(root, model.model_validate(plain_tree(root), context=context))
    except ValidationError as error:
        return Parsed(root, error)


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
        "bad_glob",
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
    """One thing wrong with one file. `field` is empty for a whole-file problem.

    `kind` is `"missing"` for a required field that is absent and is empty otherwise; it comes from
    the validation error's type, never from a value.
    """

    code: str
    path: str
    field: str
    line: int | None
    message: str
    kind: str = ""


@dataclass(frozen=True)
class LoadedRecord:
    """A record that passed its model. `tree` is the loader's node tree, for lines."""

    record_type: RecordType
    path: str
    record: AnyRecord
    tree: Mapping


@dataclass(frozen=True)
class ParsedFile:
    """A file whose YAML parsed, with its node tree. `loaded` is true when its model accepted it.

    A file that parsed but failed its model keeps its tree so the text rules (E410) can still
    read every value and key in it; its keys are then whatever the author typed.
    """

    path: str
    tree: Mapping = field(repr=False)  # holds the file's values, so a repr never shows them
    loaded: bool


@dataclass(frozen=True)
class GovernedSettings:
    """The `bearing.yaml` settings that loosen a check: the host limit for evidence links (E405,
    W405), the title threshold (W120) and the paths that may hold a binary file (E109).

    A pull request can edit its own `bearing.yaml`, so when git can say what the default branch
    has, these come from there, not from the branch being linted; `lint.content.read_content`
    makes that choice. A setting that is absent is absent: no host limit, the default threshold,
    no binary file allowed.
    """

    evidence_domains: EvidenceDomains | None = None
    title_similarity: Decimal | None = None
    binary_allow: tuple[str, ...] = ()

    @classmethod
    def of(cls, config: BearingConfig | None) -> GovernedSettings:
        if config is None:
            return cls()
        return cls(
            config.evidence_domains, config.title_similarity, tuple(config.binary_allow or ())
        )


@dataclass(frozen=True)
class RegisterLoad:
    """Records, config and problems, in a stable order.

    Problems list the config files first (bearing, roles, appetite), then the records by
    record type, path, line and code. A config file that is absent or invalid is `None`.
    `checked` counts the record files scanned, loaded or not; config files are not records.
    `file_ids` holds the ID in the file name of every scanned record file whose name parses,
    loaded or not: the record is there even when its file is broken.
    `trees` holds every file whose YAML parsed, record or config, loaded or not; `names` holds
    the path of every record file scanned, whatever its name. `baseline` is the default branch's
    record IDs, which `lint` adds after loading; it is `None` when no comparison was asked for.
    `binary_files` is the paths of the binary files HEAD tracks outside the allow-list, which
    `lint` adds with the baseline; it is `None` when they were not looked for or could not be read.
    `governing` is where the settings that loosen a check come from: the working tree's
    `bearing.yaml` as loaded, until `lint` swaps in the default branch's; `None` means they could
    not be determined, and the checks that need them do not run.
    """

    records: tuple[LoadedRecord, ...]
    problems: tuple[Problem, ...]
    bearing: BearingConfig | None = None
    roles: RolesConfig | None = None
    appetite: AppetiteConfig | None = None
    checked: int = 0
    file_ids: frozenset[RecordId] = frozenset()
    trees: tuple[ParsedFile, ...] = ()
    names: tuple[str, ...] = ()
    baseline: Baseline | None = None
    binary_files: tuple[str, ...] | None = None
    governing: GovernedSettings | None = field(default_factory=GovernedSettings)


_FOLDER_ORDER = {record_type.folder: index for index, record_type in enumerate(RecordType)}
_CONFIG_ORDER = {name: index for index, name in enumerate(CONFIG_FILES)}


def finding_order(path: str | None, line: int | None, code: str) -> tuple[int, int, str, int, str]:
    """The one order for problems and findings: the config files (bearing, roles, appetite),
    then the records by record type, path, line and code, then anything not about a file."""
    if path is None:
        return (2, 0, "", line or 0, code)
    if path in _CONFIG_ORDER:
        return (0, _CONFIG_ORDER[path], "", line or 0, code)
    folder = path.split("/", 1)[0]
    return (1, _FOLDER_ORDER.get(folder, len(_FOLDER_ORDER)), path, line or 0, code)


def load_register(root: Path) -> RegisterLoad:
    records: list[LoadedRecord] = []
    problems: list[Problem] = []
    file_ids: set[RecordId] = set()
    trees: list[ParsedFile] = []
    names: list[str] = []
    checked = 0
    with open_register(root) as register:
        bearing, config_problems = _load_config(
            register, "bearing.yaml", BearingConfig, None, trees=trees
        )
        context = {CATEGORY_IDS: adopter_category_ids(bearing)}
        roles, found_roles = _load_config(
            register, "roles.yaml", RolesConfig, None, CONFIG_KEYED["roles.yaml"], trees
        )
        appetite, found_appetite = _load_config(
            register, "appetite.yaml", AppetiteConfig, context, CONFIG_KEYED["appetite.yaml"], trees
        )
        config_problems += found_roles + found_appetite
        for record_type in RecordType:
            try:
                entries = register.scan(record_type)
            except RegisterFsError as error:
                if error.code != UNSAFE_FILE:
                    raise
                problems.append(_file_problem(UNSAFE_FILE, record_type.folder, None))
                continue
            for entry in entries:
                checked += 1
                path = f"{record_type.folder}/{entry.name}"
                names.append(path)
                with suppress(InputError):  # a bad name is E103 below; there is no ID to note
                    file_ids.add(parse_id(parse_record_filename(entry.name)[0]))
                try:
                    data = register.read_record(record_type, entry.name)
                except InputError:
                    problems.append(_file_problem(BAD_FILE_NAME, path, None))
                    continue
                except RegisterFsError as error:
                    problems.append(_file_problem(error.code or UNREADABLE, path, None))
                    continue
                found = _validate(record_type, path, data, context, trees)
                if isinstance(found, LoadedRecord):
                    records.append(found)
                else:
                    problems.extend(found)
    records.sort(key=lambda loaded: finding_order(loaded.path, None, ""))
    problems = [*config_problems, *problems]
    problems.sort(key=lambda problem: finding_order(problem.path, problem.line, problem.code))
    return RegisterLoad(
        tuple(records),
        tuple(problems),
        bearing,
        roles,
        appetite,
        checked,
        frozenset(file_ids),
        tuple(trees),
        tuple(names),
        governing=GovernedSettings.of(bearing),
    )


def _load_config[M: BaseModel](
    register: RegisterFs,
    name: str,
    model: type[M],
    context: dict[str, Any] | None,
    keyed: frozenset[str] | None = None,
    trees: list[ParsedFile] | None = None,
) -> tuple[M | None, list[Problem]]:
    """One config file: the model, or the problems that stopped it. Absent is `(None, [])`.
    A file whose YAML parsed adds its tree to `trees`, loaded or not."""
    trees = [] if trees is None else trees
    try:
        data = register.read_config(name)
    except RegisterFsError as error:
        return None, [_file_problem(error.code or UNREADABLE, name, None)]
    if data is None:
        return None, []
    try:
        parsed = parse_file(model, data, context)
    except RecordFileError as error:
        return None, [_file_problem(error.code, name, error.line, str(error))]
    if isinstance(parsed.result, ValidationError):
        trees.append(ParsedFile(name, parsed.root, False))
        found = [
            _problem(name, parsed.root, detail, config=True, keyed=keyed or frozenset())
            for detail in parsed.result.errors(include_url=False)
        ]
        return None, sorted(found, key=lambda problem: (problem.line or 0, problem.code))
    trees.append(ParsedFile(name, parsed.root, True))
    return parsed.result, []


_FILE_MESSAGES = {
    BAD_FILE_NAME: _BAD_FILE_NAME_MESSAGE,
    "BRG-E004": "the file or folder isn't a regular one inside the register, or is too large",
    UNREADABLE: _UNREADABLE_MESSAGE,
}


def _file_problem(code: str, path: str, line: int | None, message: str = "") -> Problem:
    return Problem(code, path, "", line, message or _FILE_MESSAGES.get(code, _UNREADABLE_MESSAGE))


def _validate(
    record_type: RecordType,
    path: str,
    data: bytes,
    context: dict[str, Any],
    trees: list[ParsedFile],
) -> LoadedRecord | list[Problem]:
    try:
        parsed = parse_file(MODELS[record_type], data, context)
    except RecordFileError as error:
        return [_file_problem(error.code, path, error.line, str(error))]
    if isinstance(parsed.result, ValidationError):
        trees.append(ParsedFile(path, parsed.root, False))
        return [
            _problem(path, parsed.root, detail)
            for detail in parsed.result.errors(include_url=False)
        ]
    trees.append(ParsedFile(path, parsed.root, True))
    return LoadedRecord(record_type, path, parsed.result, parsed.root)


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
    kind = "missing" if code == SCHEMA_FAILURE and error_type == "missing" else ""
    return Problem(code, path, field, line, message, kind)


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
