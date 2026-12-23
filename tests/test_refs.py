"""`schema/refs.py`: the one way lint (BRG-E111) and `brg renumber` find a reference. The schema
sync test is what makes a Ref field added to a model later impossible to miss."""

from _records import FIXTURES

from bearing_register.core.ids import RecordId
from bearing_register.register import load_register
from bearing_register.schema import fieldref
from bearing_register.schema.refs import field_path, ref_locations, set_at, walk
from bearing_register.schema.risk import Risk

# The 13 fields that hold a reference, by record folder, as `docs/fields.md` writes them.
REF_FIELDS = {
    "risks": {"parent", "related[]", "superseded_by", "response.secondary_risks[]"},
    "issues": {"risks[]", "superseded_by"},
    "findings": {"risks[]", "superseded_by"},
    "controls": {"risks[]", "superseded_by"},
    "acceptances": {"risk", "supersedes", "superseded_by"},
}


def test_the_table_has_thirteen_fields() -> None:
    assert sum(len(paths) for paths in REF_FIELDS.values()) == 13


def test_every_field_the_schema_marks_as_a_ref_is_in_the_table() -> None:
    marked: dict[str, set[str]] = {}
    for row in fieldref.rows():
        if row.type_name in ("ref", "list of ref"):
            marked.setdefault(f"{row.record_type.lower()}s", set()).add(row.field)
    assert marked == {
        folder: {path.removesuffix("[]") for path in paths} for folder, paths in REF_FIELDS.items()
    }


def test_the_full_fixture_sets_every_ref_field_and_the_walk_finds_each_one() -> None:
    found: dict[str, set[str]] = {}
    for loaded in load_register(FIXTURES / "full").records:
        folder = loaded.path.split("/")[0]
        for loc, value in ref_locations(loaded.record):
            assert isinstance(value, RecordId)
            found.setdefault(folder, set()).add(field_path(loc))
    assert found == REF_FIELDS


def test_a_records_own_id_is_not_a_reference() -> None:
    for loaded in load_register(FIXTURES / "minimal").records:
        assert all(loc != ("id",) for loc, _ in ref_locations(loaded.record))


def test_the_walk_enters_models_and_lists() -> None:
    risk = next(
        loaded.record
        for loaded in load_register(FIXTURES / "full").records
        if isinstance(loaded.record, Risk)
    )
    locs = {loc for loc, _ in walk(risk)}
    assert ("response", "secondary_risks", 0) in locs
    assert field_path(("response", "secondary_risks", 0)) == "response.secondary_risks[]"


def test_set_at_changes_a_copy_in_a_nested_list() -> None:
    tree = {"response": {"secondary_risks": ("R-0001", "R-0002")}, "id": "R-0003"}
    changed = set_at(tree, ("response", "secondary_risks", 1), "R-0009")
    assert changed == {"response": {"secondary_risks": ("R-0001", "R-0009")}, "id": "R-0003"}
    assert tree["response"]["secondary_risks"] == ("R-0001", "R-0002")  # the original is untouched
