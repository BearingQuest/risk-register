"""What the default branch's records and HEAD's files say (R12, R14, R40).

`read_content` adds to a loaded register what the rules that need file content compare with: the
title and status of each record the default branch holds (BRG-W120, BRG-E202), and which of the
files HEAD tracks are binary (BRG-E109). It is one read of git's object database: the blobs of the
default branch's records and its `bearing.yaml`, whole, and the first bytes of every tracked file,
together. Blobs go through the strict loader and the record models exactly as working-tree files
do, with the working tree's adopter categories; a record that fails is left out and never
reported, because this branch is not to blame for it.

The allow-list for BRG-E109 is `binary_allow` in the default branch's `bearing.yaml`, never the
pull request's copy: a branch could otherwise add a binary file and widen the list in one change.
Only a default branch with no `bearing.yaml` falls back to the working tree's.

If git cannot be read for this, or the default branch's `bearing.yaml` is there but does not load,
the baseline is skipped, so BRG-W301 (or BRG-E301) says so: a comparison that could not be made
never passes quietly.
"""

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from bearing_register import git
from bearing_register.core.baseline import ABSENT, UNREADABLE, Baseline, RecordFacts, parse_files
from bearing_register.core.binary import HEAD_BYTES, looks_binary
from bearing_register.core.globs import matches
from bearing_register.core.ids import RecordId, RecordType, type_for_prefix
from bearing_register.errors import RecordFileError
from bearing_register.register import MODELS, RegisterLoad
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.common import plain_tree
from bearing_register.schema.config import BearingConfig, adopter_category_ids
from bearing_register.schema.taxonomy import CATEGORY_IDS
from bearing_register.yamlio.loader import MAX_BYTES, load_mapping


def read_facts(record_type: RecordType, data: bytes, context: dict[str, Any]) -> RecordFacts | None:
    """The title and status in a record file's bytes, or None if it does not load."""
    try:
        record = MODELS[record_type].model_validate(plain_tree(load_mapping(data)), context=context)
    except RecordFileError, ValidationError:
        return None
    title = None if isinstance(record, Acceptance) else record.title
    return RecordFacts(title, record.status.value)


def read_bearing(data: bytes) -> BearingConfig | None:
    """The `bearing.yaml` in these bytes, loaded as `load_register` loads it, or None."""
    try:
        return BearingConfig.model_validate(plain_tree(load_mapping(data)))
    except RecordFileError, ValidationError:
        return None


def read_content(root: Path, loaded: RegisterLoad) -> RegisterLoad:
    """`loaded` with the baseline's facts and the binary files filled in, from `root`'s git.

    Nothing is read when the baseline is skipped, and the baseline becomes skipped when the content
    can't be read, or when the default branch's `bearing.yaml` is there and can't be loaded.
    """
    baseline = loaded.baseline
    if baseline is None or baseline.state == "skipped":
        return loaded
    skipped = replace(loaded, baseline=Baseline("skipped", required=baseline.required))
    tracked = git.tracked_files(root)
    if tracked is None and git.has_commits(root):
        return skipped
    if baseline.tip_bearing == UNREADABLE:
        return skipped
    files = parse_files(tracked or b"")
    whole = {*baseline.tip_oids.values(), *baseline.base_oids.values()}
    if baseline.tip_bearing != ABSENT:
        whole.add(baseline.tip_bearing)
    blobs = git.read_blobs(root, whole, set(files.values()), MAX_BYTES, HEAD_BYTES)
    if blobs is None:
        return skipped
    allow = _allow_list(loaded, baseline, blobs.whole)
    if allow is None:
        return skipped
    context = {CATEGORY_IDS: adopter_category_ids(loaded.bearing)}
    facts = replace(
        baseline,
        tip_facts=_facts(baseline.tip_oids, blobs.whole, context),
        base_facts=_facts(baseline.base_oids, blobs.whole, context),
    )
    binary = tuple(
        sorted(
            path
            for path, oid in files.items()
            if oid in blobs.heads and looks_binary(blobs.heads[oid]) and not matches(path, allow)
        )
    )
    return replace(loaded, baseline=facts, binary_files=binary)


def _allow_list(
    loaded: RegisterLoad, baseline: Baseline, blobs: Mapping[str, bytes]
) -> tuple[str, ...] | None:
    """`binary_allow` from the default branch's `bearing.yaml`, so a pull request can't widen the
    list it is judged by. Only when the default branch has no `bearing.yaml` (a first commit) is
    the working tree's used. None when the default branch's file is there but does not load."""
    if baseline.tip_bearing == ABSENT:
        config = loaded.bearing
    else:
        data = blobs.get(baseline.tip_bearing)
        config = read_bearing(data) if data is not None else None
        if config is None:
            return None
    return tuple(config.binary_allow or ()) if config else ()


def _facts(
    oids: Mapping[RecordId, str], blobs: Mapping[str, bytes], context: dict[str, Any]
) -> dict[RecordId, RecordFacts]:
    found: dict[RecordId, RecordFacts] = {}
    for record_id, oid in oids.items():
        data = blobs.get(oid)
        if data is None:
            continue
        facts = read_facts(type_for_prefix(record_id.prefix), data, context)
        if facts is not None:
            found[record_id] = facts
    return found
