"""The baseline: which record IDs the default branch holds, read from file names alone (R9, R11).

Two snapshots of the default branch: its tip, for ID collisions, and its merge-base with the
branch being linted, for the delete guard. Records are matched by the ID in the file name, never by
path, so a slug rename is the same record. Nothing here reads record content or runs git: the
caller passes the bytes of `git ls-tree -r -z`, and what does not look like a record file is
ignored, because git output is data.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from bearing_register.core.ids import RecordId, RecordType, parse_id
from bearing_register.core.slug import parse_record_filename
from bearing_register.errors import InputError

# A regular file, not a symlink (120000) or a submodule (160000).
REGULAR_MODES = frozenset({"100644", "100755"})
_FOLDERS = {record_type.folder: record_type for record_type in RecordType}


@dataclass(frozen=True)
class Baseline:
    """`tip` and `base` map each record ID to its path (relative to the register folder).

    `state` is "compared" when the default branch was read (an empty map is a branch with no
    records, or no commits at all) and "skipped" when it could not be. `required` is
    `--require-baseline`: a skipped baseline is then an error.
    """

    state: Literal["compared", "skipped"]
    tip: Mapping[RecordId, str] = field(default_factory=lambda: MappingProxyType({}))
    base: Mapping[RecordId, str] = field(default_factory=lambda: MappingProxyType({}))
    required: bool = False


def parse_tree(output: bytes) -> dict[RecordId, str]:
    """The record files in `git ls-tree -r -z` output, as ID to path.

    Each entry is `<mode> <type> <object>\\t<path>`, ending in NUL. Only regular files directly
    inside a record folder whose name is a record file name of that folder's type count. If two
    files hold one ID the first path in the output wins.
    """
    found: dict[RecordId, str] = {}
    for entry in output.split(b"\x00"):
        meta, tab, raw_path = entry.partition(b"\t")
        if not tab:
            continue
        fields = meta.split(b" ")
        if (
            len(fields) != 3
            or fields[1] != b"blob"
            or fields[0].decode("ascii", "replace") not in (REGULAR_MODES)
        ):
            continue
        try:
            path = raw_path.decode("utf-8")
        except UnicodeDecodeError:
            continue
        record_id = _record_id(path)
        if record_id is not None:
            found.setdefault(record_id, path)
    return found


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
