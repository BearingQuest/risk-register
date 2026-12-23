"""What `brg renumber` decides without touching a file (R10): which file to renumber, the new file
name, and where free text mentions an ID. No I/O.

"Merged" means the default branch's merge-base holds the ID: a record there has an ID that never
changes, and a record this branch added does not. Records are matched by the ID in the file name,
as lint's E310 does, so a slug rename is the same record; the file at the merge-base's path is the
merged one when two files hold the ID.
"""

import re
from collections.abc import Sequence

from bearing_register.core.slug import EXTENSION, parse_record_filename
from bearing_register.errors import InputError

NO_SUCH_RECORD = "there is no record with that ID in this register"
MERGED = (
    "that record is already on the default branch, and a merged ID never changes; "
    "nothing was written"
)
CANT_TELL = (
    "the default branch holds that ID, but none of the files here is the one it holds, so "
    "brg can't tell which to renumber; run brg lint to see them"
)


def candidates(paths: Sequence[str], merged: str | None) -> tuple[str, ...]:
    """The files that may be renumbered, from the paths in the working tree that hold one ID and
    the path the default branch's merge-base holds it at (None if it is not there).

    A file at the merge-base path is the merged record and never changes. With nothing at the
    merge-base, every file is a candidate. Raises `InputError` when nothing may be renumbered: no
    file; only the merged record, whether still at the merge-base path or renamed since (a lone file
    with an ID the merge-base holds is that record); or two or more files and none at the
    merge-base path, so brg can't tell which is the merged one. The result is sorted, so the
    numbered choice is stable.
    """
    if not paths:
        raise InputError(NO_SUCH_RECORD)
    if merged is None:
        return tuple(sorted(paths))
    if merged in paths:
        others = tuple(sorted(path for path in paths if path != merged))
        if not others:
            raise InputError(MERGED)
        return others
    if len(paths) == 1:
        raise InputError(MERGED)
    raise InputError(CANT_TELL)


def new_filename(old_filename: str, new_id: str) -> str:
    """The file name for the record with `new_id`: the same slug, the new ID."""
    _, slug = parse_record_filename(old_filename)
    return f"{new_id}-{slug}{EXTENSION}"


def mentions(text: str, record_id: str) -> bool:
    """Whether `text` names `record_id` as a whole ID: not as part of a longer number (R-00012)
    or a longer word (AR-0001)."""
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(record_id)}(?![0-9])", text) is not None
