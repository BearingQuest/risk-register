"""`brg renumber` rewrites every reference field, in every record type. The `full` fixture holds
all 13 (tests/test_refs.py); here each of its five records is renumbered in turn with every
reference pointing at a record the register holds, so a reference left on the old ID is a BRG-E111
and the lint after is the proof."""

import shutil
from pathlib import Path

import pytest
from _git import branch_from, commit, git, init_repo
from _new_setup import CONFIG, ROLES
from _records import FIXTURES
from _renumber_setup import errors, renumber

from bearing_register.core.ids import RecordType, format_id
from bearing_register.register import load_register
from bearing_register.schema.refs import field_path, ref_locations

# Each reference of the `full` fixture changed to name a record the fixture holds.
POINT_AT_SELF = {
    "risks/R-0001-stolen-password.yaml": [
        ("secondary_risks: [R-0002]", "secondary_risks: [R-0001]"),
        ("parent: R-0003", "parent: R-0001"),
        ("related: [R-0002, R-0004]", "related: [R-0001]"),
        ("superseded_by: R-0005", "superseded_by: R-0001"),
    ],
    "issues/I-0001-backup-restore-failed.yaml": [
        ("risks: [R-0001, R-0002]", "risks: [R-0001]"),
        ("superseded_by: I-0002", "superseded_by: I-0001"),
    ],
    "findings/F-0001-open-admin-port.yaml": [("superseded_by: F-0002", "superseded_by: F-0001")],
    "controls/C-0001-password-manager.yaml": [("superseded_by: C-0002", "superseded_by: C-0001")],
    "acceptances/A-0001-stolen-password.yaml": [
        ("supersedes: A-0009", "supersedes: A-0001"),
        ("superseded_by: A-0002", "superseded_by: A-0001"),
    ],
}
MINIMAL = FIXTURES / "minimal"
# The roles the `full` fixture's records name as owners, beside the ones the other tests use.
FIXTURE_ROLES = ROLES.replace(
    "roles:\n",
    "roles:\n  it-operations:\n    members: [gina-ops]\n"
    "  platform-engineering:\n    members: [hal-plat]\n",
    1,
)


def register_with_clash(tmp_path: Path, record_type: RecordType) -> Path:
    """The `full` records on a branch, every reference resolving; `main` has taken the same ID for
    a different record of the type."""
    folder = init_repo(tmp_path / "refs")
    commit(folder, {**CONFIG, "roles.yaml": FIXTURE_ROLES}, "register")
    branch_from(folder, "feat/refs", git(folder, "rev-parse", "HEAD"))
    shutil.copytree(FIXTURES / "full", folder, dirs_exist_ok=True)
    for path, changes in POINT_AT_SELF.items():
        text = (folder / path).read_text(encoding="utf-8")
        for old, new in changes:
            assert old in text, (path, old)
            text = text.replace(old, new)
        (folder / path).write_text(text, encoding="utf-8")
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "-m", "records")
    git(folder, "checkout", "--quiet", "main")
    taken = next((MINIMAL / record_type.folder).glob("*.yaml"))
    target = folder / record_type.folder / f"{taken.name[:6]}-taken-on-main.yaml"
    target.parent.mkdir(exist_ok=True)
    shutil.copy(taken, target)
    git(folder, "add", "--all")
    git(folder, "commit", "--quiet", "-m", "taken on main")
    git(folder, "checkout", "--quiet", "feat/refs")
    return folder


@pytest.mark.parametrize("record_type", list(RecordType), ids=lambda kind: kind.folder)
def test_every_reference_to_the_record_follows_it(tmp_path: Path, record_type: RecordType) -> None:
    folder = register_with_clash(tmp_path, record_type)
    old = format_id(record_type.prefix, 1)
    new = format_id(record_type.prefix, 2)
    assert errors(folder) == ["BRG-E106"]
    assert renumber(folder, old, ["y"]) == 0
    assert errors(folder) == []  # no reference is left on an ID the tree no longer holds
    for loaded in load_register(folder).records:
        for loc, value in ref_locations(loaded.record):
            assert str(value) != old, (loaded.path, field_path(loc))
    assert (
        any(
            str(value) == new
            for loaded in load_register(folder).records
            for _, value in ref_locations(loaded.record)
        )
        or record_type is not RecordType.RISK
    )


def test_the_risks_own_references_to_itself_follow_it(tmp_path: Path) -> None:
    folder = register_with_clash(tmp_path, RecordType.RISK)
    renumber(folder, "R-0001", ["y"])
    (record,) = [
        loaded for loaded in load_register(folder).records if loaded.record_type is RecordType.RISK
    ]
    found = {field_path(loc): str(value) for loc, value in ref_locations(record.record)}
    assert found == {
        "response.secondary_risks[]": "R-0002",
        "parent": "R-0002",
        "related[]": "R-0002",
        "superseded_by": "R-0002",
    }
