"""The baseline: which record IDs the default branch holds, and what they say (R9, R11, R12, R40).

Two snapshots of the default branch: its tip, for ID collisions and similar titles, and its
merge-base with the branch being linted, for the delete guard and the status sequence. Records are
matched by the ID in the file name, never by path, so a slug rename is the same record. Nothing here
reads a file or runs git: the caller passes the bytes of `git ls-tree -r -z` and the facts it read
from the blobs, and what does not look like a record file is ignored, because git output is data.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from bearing_register.core.ids import RecordId, RecordType, parse_id
from bearing_register.core.slug import parse_record_filename
from bearing_register.errors import InputError

# A regular file, not a symlink (120000) or a submodule (160000).
REGULAR_MODES = frozenset({"100644", "100755"})
# A git object ID in full: SHA-1 (40) or SHA-256 (64), lowercase.
OBJECT_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
# What the default branch's tip holds at the root for one config file: nothing, something that is
# not a regular file (a symlink, a folder), or a regular file (its object ID, never one of these).
ABSENT = "absent"
UNREADABLE = "unreadable"
_FOLDERS = {record_type.folder: record_type for record_type in RecordType}


def _empty[V]() -> Mapping[RecordId, V]:
    return MappingProxyType({})


@dataclass(frozen=True)
class RecordFacts:
    """What a record on the default branch says that the content rules compare: its title (an
    acceptance has none) and its status. Read from a blob that loaded and passed its model."""

    title: str | None = field(repr=False)
    status: str = field(repr=False)


@dataclass(frozen=True)
class Baseline:
    """`tip` and `base` map each record ID to its path (relative to the register folder).

    `state` is "compared" when the default branch was read (an empty map is a branch with no
    records, or no commits at all) and "skipped" when it could not be. `required` is
    `--require-baseline`: a skipped baseline is then an error. `tip_oids` and `base_oids` map the
    same IDs to their object IDs, for reading the blobs. `tip_facts` and `base_facts` hold what the
    blobs say, for the IDs whose blob could be read and loaded; the others are absent.
    `tip_bearing` is what the tip holds at `bearing.yaml`: `ABSENT`, `UNREADABLE` or an object ID.
    `has_history` is false only for a folder that is not in a git repository, which has no default
    branch to read the settings that loosen a check from.
    """

    state: Literal["compared", "skipped"]
    tip: Mapping[RecordId, str] = field(default_factory=_empty)
    base: Mapping[RecordId, str] = field(default_factory=_empty)
    required: bool = False
    tip_oids: Mapping[RecordId, str] = field(default_factory=_empty, repr=False)
    base_oids: Mapping[RecordId, str] = field(default_factory=_empty, repr=False)
    tip_facts: Mapping[RecordId, RecordFacts] = field(default_factory=_empty, repr=False)
    base_facts: Mapping[RecordId, RecordFacts] = field(default_factory=_empty, repr=False)
    tip_bearing: str = ABSENT
    has_history: bool = True


def _blobs(output: bytes) -> Iterator[tuple[str, str]]:
    """The regular files in `git ls-tree -r -z` output, as (path, object ID).

    Each entry is `<mode> <type> <object>\\t<path>`, ending in NUL. Anything else is skipped.
    """
    for entry in output.split(b"\x00"):
        meta, tab, raw_path = entry.partition(b"\t")
        if not tab:
            continue
        fields = meta.split(b" ")
        if (
            len(fields) != 3
            or fields[1] != b"blob"
            or fields[0].decode("ascii", "replace") not in REGULAR_MODES
        ):
            continue
        oid = fields[2].decode("ascii", "replace")
        if OBJECT_ID.fullmatch(oid) is None:
            continue
        try:
            path = raw_path.decode("utf-8")
        except UnicodeDecodeError:
            continue
        yield path, oid


def parse_config(output: bytes, name: str) -> str:
    """What `git ls-tree -r -z` output holds at the root file `name`: `ABSENT` when nothing is
    there, the object ID when it is a regular file, and `UNREADABLE` when the path is anything
    else (a symlink, a submodule, or a folder with files under it) or the entry is malformed."""
    found = ABSENT
    for entry in output.split(b"\x00"):
        meta, tab, raw_path = entry.partition(b"\t")
        if not tab:
            continue
        path = raw_path.decode("utf-8", "replace")
        if path.startswith(f"{name}/"):
            return UNREADABLE
        if path != name:
            continue
        fields = meta.split(b" ")
        oid = fields[2].decode("ascii", "replace") if len(fields) == 3 else ""
        regular = (
            len(fields) == 3
            and fields[1] == b"blob"
            and fields[0].decode("ascii", "replace") in REGULAR_MODES
            and OBJECT_ID.fullmatch(oid) is not None
        )
        found = oid if regular else UNREADABLE
    return found


def parse_files(output: bytes) -> dict[str, str]:
    """Every regular file in `git ls-tree -r -z` output, as path to object ID."""
    return dict(_blobs(output))


def _records(output: bytes) -> dict[RecordId, tuple[str, str]]:
    """Each record file's ID, path and object ID. Only regular files directly inside a record
    folder whose name is a record file name of that folder's type count. If two files hold one ID
    the first in the output wins."""
    found: dict[RecordId, tuple[str, str]] = {}
    for path, oid in _blobs(output):
        record_id = _record_id(path)
        if record_id is not None:
            found.setdefault(record_id, (path, oid))
    return found


def parse_tree(output: bytes) -> dict[RecordId, str]:
    """The record files in `git ls-tree -r -z` output, as ID to path."""
    return {record_id: path for record_id, (path, _oid) in _records(output).items()}


def parse_oids(output: bytes) -> dict[RecordId, str]:
    """The same record files as `parse_tree`, as ID to object ID."""
    return {record_id: oid for record_id, (_path, oid) in _records(output).items()}


def _record_id(path: str) -> RecordId | None:
    folder, slash, name = path.partition("/")
    record_type = _FOLDERS.get(folder)
    if record_type is None or not slash:
        return None
    try:
        text, _slug = parse_record_filename(name)
        record_id = parse_id(text)
    except InputError:
        return None
    return record_id if record_id.prefix == record_type.prefix else None
