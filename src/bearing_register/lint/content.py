"""What the default branch's records and HEAD's files say (R12, R14, R40).

`read_content` adds to a loaded register what the rules that need file content compare with: the
title and status of each record the default branch holds (BRG-W120, BRG-E202), and which of the
files HEAD tracks are binary (BRG-E109). It is one read of git's object database: the blobs of the
default branch's records, whole, and the first bytes of every tracked file the allow-list does not
cover, together. Blobs go through the strict loader and the record models exactly as working-tree
files do, with the working tree's adopter categories; one that fails is left out and never
reported, because this branch is not to blame for it.

If git cannot be read for this, the baseline is skipped, so BRG-W301 (or BRG-E301) says so: a
comparison that could not be made never passes quietly.
"""

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from bearing_register import git
from bearing_register.core.baseline import Baseline, RecordFacts, parse_files
from bearing_register.core.binary import HEAD_BYTES, looks_binary
from bearing_register.core.globs import matches
from bearing_register.core.ids import RecordId, RecordType, type_for_prefix
from bearing_register.errors import RecordFileError
from bearing_register.register import MODELS, RegisterLoad
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.common import plain_tree
from bearing_register.schema.config import adopter_category_ids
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


def read_content(root: Path, loaded: RegisterLoad) -> RegisterLoad:
    """`loaded` with the baseline's facts and the binary files filled in, from `root`'s git."""
    baseline = loaded.baseline
    if baseline is None:
        return loaded
    tracked = git.tracked_files(root)
    if tracked is None and git.has_commits(root):
        return replace(loaded, baseline=Baseline("skipped", required=baseline.required))
    allow = (loaded.bearing.binary_allow or ()) if loaded.bearing else ()
    candidates = {
        path: oid for path, oid in parse_files(tracked or b"").items() if not matches(path, allow)
    }
    whole: set[str] = set()
    if baseline.state == "compared":
        whole = {*baseline.tip_oids.values(), *baseline.base_oids.values()}
    blobs = git.read_blobs(root, whole, set(candidates.values()), MAX_BYTES, HEAD_BYTES)
    if blobs is None:
        return replace(loaded, baseline=Baseline("skipped", required=baseline.required))
    context = {CATEGORY_IDS: adopter_category_ids(loaded.bearing)}
    facts = replace(
        baseline,
        tip_facts=_facts(baseline.tip_oids, blobs.whole, context),
        base_facts=_facts(baseline.base_oids, blobs.whole, context),
    )
    binary = tuple(
        sorted(
            path
            for path, oid in candidates.items()
            if oid in blobs.heads and looks_binary(blobs.heads[oid])
        )
    )
    return replace(loaded, baseline=facts, binary_files=binary)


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
