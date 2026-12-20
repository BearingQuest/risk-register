"""Helpers shared by the record-model tests: the fixture files and strict parsing of text."""

from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ValidationError

from bearing_register.core.ids import RecordType
from bearing_register.register import parse_file
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.common import plain_tree
from bearing_register.schema.control import Control
from bearing_register.schema.finding import Finding
from bearing_register.schema.issue import Issue
from bearing_register.schema.risk import Risk
from bearing_register.yamlio.loader import load_mapping

CANARY = "hunter2-do-not-echo"
FIXTURES = Path(__file__).parent / "fixtures" / "records"

MODELS: dict[RecordType, type[BaseModel]] = {
    RecordType.RISK: Risk,
    RecordType.ISSUE: Issue,
    RecordType.FINDING: Finding,
    RecordType.CONTROL: Control,
    RecordType.ACCEPTANCE: Acceptance,
}


def fixture_text(kind: str, record_type: RecordType) -> str:
    """The text of the one fixture record of this type, from `minimal` or `full`."""
    folder = FIXTURES / kind / record_type.folder
    (path,) = sorted(folder.glob("*.yaml"))
    return path.read_text(encoding="utf-8")


def tree(text: str) -> object:
    """What `register.py` hands the models: the loader's tree as dicts, tuples and text."""
    return plain_tree(load_mapping(text.encode("utf-8")))


def parse(
    record_type: RecordType, text: str, context: Mapping[str, object] | None = None
) -> object:
    return MODELS[record_type].model_validate(
        tree(text), context=dict(context) if context else None
    )


def drop(text: str, key: str) -> str:
    """The text without the top-level `key:` line (single-line values only)."""
    kept = [line for line in text.splitlines() if not line.startswith(f"{key}:")]
    assert len(kept) == len(text.splitlines()) - 1, key
    return "\n".join(kept) + "\n"


def replace(text: str, key: str, value: str) -> str:
    """The text with the top-level `key:` line's value replaced (single-line values only)."""
    lines = text.splitlines()
    found = [i for i, line in enumerate(lines) if line.startswith(f"{key}:")]
    assert len(found) == 1, key
    lines[found[0]] = f"{key}: {value}"
    return "\n".join(lines) + "\n"


def reload[M: BaseModel](
    model: type[M], data: bytes, context: Mapping[str, object] | None = None
) -> M:
    """A file's bytes loaded and validated as `load_register` does it, through `parse_file`.
    Fails the test if the file doesn't load."""
    parsed = parse_file(model, data, dict(context) if context else None)
    assert not isinstance(parsed.result, ValidationError), parsed.result.errors()
    return parsed.result
