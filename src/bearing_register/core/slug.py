"""Slugs and record file names: <ID>-<slug>.yaml (PRD 5.1)."""

import re
import unicodedata

from bearing_register.core.ids import ID_PATTERN, parse_id
from bearing_register.errors import InputError

SLUG_MAX = 40
FALLBACK_SLUG = "record"
EXTENSION = ".yaml"
NAME_MAX_BYTES = 255

SLUG_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_FILENAME = re.compile(rf"(?P<id>{ID_PATTERN.pattern})-(?P<slug>{SLUG_PATTERN.pattern})")
_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(title: str) -> str:
    """Lower-case ASCII words joined by hyphens, at most 40 characters, never empty.

    Letters are folded with NFKD; what has no ASCII form is dropped (so the German
    sharp s, which has none, disappears).
    """
    folded = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    slug = _NOT_SLUG.sub("-", folded.lower()).strip("-")
    return slug[:SLUG_MAX].strip("-") or FALLBACK_SLUG


def parse_record_filename(name: str) -> tuple[str, str]:
    """Split R-0042-some-title.yaml into ("R-0042", "some-title"), or raise InputError.

    The guards run first and each has its own message; the final shape check would
    reject the same names, so they are a second line of defence.
    """
    if "/" in name or "\\" in name:
        raise InputError("a record file name can't contain a path separator")
    if ".." in name:
        raise InputError("a record file name can't contain '..'")
    if "\x00" in name:
        raise InputError("a record file name can't contain a NUL character")
    if name.startswith("."):
        raise InputError("a record file name can't start with a dot")
    if not name.endswith(EXTENSION):
        raise InputError(f"a record file name must end in {EXTENSION}")
    if len(name.encode("utf-8")) > NAME_MAX_BYTES:
        raise InputError("a record file name is too long")
    match = _FILENAME.fullmatch(name[: -len(EXTENSION)])
    if match is None:
        raise InputError("a record file name looks like R-0042-short-title.yaml")
    parse_id(match["id"])  # refuses number 0
    return match["id"], match["slug"]
