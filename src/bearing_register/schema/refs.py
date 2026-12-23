"""Where a record refers to another record, found the one way lint and `brg renumber` share.

A reference is any `RecordId` value in a loaded record other than the record's own `id`. Finding
them by value, from the validated model, means a Ref field added to a model later is found with no
list to update: the `RiskRef`, `IssueRef` and the other `*Ref` types all parse to a `RecordId`, and
`tests/test_refs.py` checks that every field marked `TypeInfo("ref")` in the schema is one of them.
"""

from collections.abc import Iterator

from pydantic import BaseModel

from bearing_register.core.ids import RecordId

type Loc = tuple[str | int, ...]


def walk(value: object, loc: Loc = ()) -> Iterator[tuple[Loc, object]]:
    """Every field value of a record with its location: nested models and lists are entered."""
    if isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from walk(getattr(value, name), (*loc, name))
    elif isinstance(value, tuple):
        for position, item in enumerate(value):
            yield from walk(item, (*loc, position))
    else:
        yield loc, value


def field_path(loc: Loc) -> str:
    """A location as `docs/fields.md` writes it: dots between names, `[]` for a list position."""
    path = ""
    for part in loc:
        if isinstance(part, int):
            path += "[]"
        else:
            path += f".{part}" if path else part
    return path


def ref_locations(record: BaseModel) -> Iterator[tuple[Loc, RecordId]]:
    """Every reference to a record in `record`, with its location. The record's own `id` is not
    one."""
    for loc, value in walk(record):
        if isinstance(value, RecordId) and loc != ("id",):
            yield loc, value


def set_at(node: object, loc: Loc, value: object) -> object:
    """`node` (a parsed record's plain tree) with `value` at `loc`; nothing is changed in place."""
    if not loc:
        return value
    step, rest = loc[0], loc[1:]
    if isinstance(step, int):
        items = list(node) if isinstance(node, tuple | list) else []
        items[step] = set_at(items[step], rest, value)
        return tuple(items)
    mapping = dict(node) if isinstance(node, dict) else {}
    mapping[step] = set_at(mapping.get(step), rest, value)
    return mapping
