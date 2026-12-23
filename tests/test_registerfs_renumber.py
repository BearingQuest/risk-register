"""`RegisterFs.renumber_record`: the new file, the referring files and the removal of the old file
as one operation. Checked in memory first, every file read again, and everything put back if any
step fails or Ctrl-C comes (a failure injected at each step, as for `create_new_register`)."""

import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from _emitted import forge_emitted_for_tests

from bearing_register import registerfs
from bearing_register.core.ids import RecordType
from bearing_register.errors import (
    InputError,
    PromptCancelledError,
    RecordExistsError,
    RegisterFsError,
)
from bearing_register.registerfs import RENUMBER_CHANGED, Rewrite, open_register
from bearing_register.yamlio.loader import MAX_BYTES

OLD = "R-0001-stolen-password.yaml"
NEW = "R-0002-stolen-password.yaml"
ISSUE = "I-0001-backup-failed.yaml"
ACCEPTANCE = "A-0001-accept-it.yaml"
OLD_BYTES = b"id: R-0001\ntitle: old\n"
ISSUE_BYTES = b"id: I-0001\nrisks:\n  - R-0001\n"
ACCEPTANCE_BYTES = b"id: A-0001\nrisk: R-0001\n"


@pytest.fixture
def register(tmp_path: Path) -> Path:
    for folder, name, data in (
        ("risks", OLD, OLD_BYTES),
        ("issues", ISSUE, ISSUE_BYTES),
        ("acceptances", ACCEPTANCE, ACCEPTANCE_BYTES),
    ):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_bytes(data)
    return tmp_path


def tree(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def plan() -> tuple[Rewrite, list[Rewrite]]:
    old = Rewrite(
        RecordType.RISK, OLD, OLD_BYTES, forge_emitted_for_tests(b"id: R-0002\ntitle: old\n")
    )
    issue = Rewrite(
        RecordType.ISSUE,
        ISSUE,
        ISSUE_BYTES,
        forge_emitted_for_tests(b"id: I-0001\nrisks:\n  - R-0002\n"),
    )
    acceptance = Rewrite(
        RecordType.ACCEPTANCE,
        ACCEPTANCE,
        ACCEPTANCE_BYTES,
        forge_emitted_for_tests(b"id: A-0001\nrisk: R-0002\n"),
    )
    return old, [issue, acceptance]


def renumber(root: Path, new: str = NEW, **changes: object) -> None:
    old, rewrites = plan()
    with open_register(root) as register:
        register.renumber_record(old, new, rewrites)


def test_the_new_file_is_made_the_referring_files_replaced_and_the_old_file_removed(
    register: Path,
) -> None:
    renumber(register)
    assert tree(register) == {
        f"risks/{NEW}": b"id: R-0002\ntitle: old\n",
        f"issues/{ISSUE}": b"id: I-0001\nrisks:\n  - R-0002\n",
        f"acceptances/{ACCEPTANCE}": b"id: A-0001\nrisk: R-0002\n",
    }


def test_no_temp_file_is_left(register: Path) -> None:
    renumber(register)
    assert not [name for name in tree(register) if ".brg-tmp-" in name]


def test_with_nothing_to_rewrite_only_the_record_moves(register: Path) -> None:
    old, _ = plan()
    with open_register(register) as fs:
        fs.renumber_record(old, NEW, [])
    assert (register / "risks" / NEW).exists()
    assert not (register / "risks" / OLD).exists()
    assert (register / "issues" / ISSUE).read_bytes() == ISSUE_BYTES


# -- checked in memory, before any file is touched ----------------------------------------


@pytest.mark.parametrize("bad", [b"id: R-0002\n", bytearray(b"x"), "id: R-0002\n", None])
def test_anything_but_an_emitted_is_refused_for_every_item(register: Path, bad: object) -> None:
    before = tree(register)
    old, rewrites = plan()
    with open_register(register) as fs:
        with pytest.raises(InputError, match="emitter"):
            fs.renumber_record(
                Rewrite(old.record_type, old.filename, old.before, bad), NEW, rewrites
            )  # type: ignore[arg-type]
        with pytest.raises(InputError, match="emitter"):
            fs.renumber_record(
                old,
                NEW,
                [Rewrite(RecordType.ISSUE, ISSUE, ISSUE_BYTES, bad)],  # type: ignore[arg-type]
            )
    assert tree(register) == before


def test_the_same_id_is_refused(register: Path) -> None:
    before = tree(register)
    with pytest.raises(InputError, match="new ID"):
        renumber(register, "R-0001-another-slug.yaml")
    assert tree(register) == before


def test_a_new_name_with_another_prefix_is_refused(register: Path) -> None:
    with pytest.raises(InputError, match="match its folder"):
        renumber(register, "I-0002-stolen-password.yaml")


@pytest.mark.parametrize(
    "name", ["../R-0002-x.yaml", "R-0002.yaml", "R-0002-x.txt", ".R-0002-x.yaml"]
)
def test_a_bad_new_name_is_refused(register: Path, name: str) -> None:
    before = tree(register)
    with pytest.raises(InputError):
        renumber(register, name)
    assert tree(register) == before


def test_one_file_may_be_changed_only_once(register: Path) -> None:
    old, rewrites = plan()
    before = tree(register)
    with open_register(register) as fs, pytest.raises(InputError, match="only once"):
        fs.renumber_record(old, NEW, [*rewrites, rewrites[0]])
    assert tree(register) == before


def test_the_old_file_may_not_also_be_a_rewrite(register: Path) -> None:
    old, _ = plan()
    with open_register(register) as fs, pytest.raises(InputError, match="only once"):
        fs.renumber_record(old, NEW, [old])


def test_a_body_over_the_size_cap_is_refused_before_anything_is_made(register: Path) -> None:
    old, rewrites = plan()
    huge = Rewrite(
        RecordType.ISSUE, ISSUE, ISSUE_BYTES, forge_emitted_for_tests(b"x" * (MAX_BYTES + 1))
    )
    before = tree(register)
    with open_register(register) as fs, pytest.raises(RegisterFsError, match="larger than"):
        fs.renumber_record(old, NEW, [huge, rewrites[1]])
    assert tree(register) == before


# -- the stale-file check ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("folder", "name"), [("risks", OLD), ("issues", ISSUE), ("acceptances", ACCEPTANCE)]
)
def test_a_file_that_changed_refuses_and_writes_nothing(
    register: Path, folder: str, name: str
) -> None:
    (register / folder / name).write_bytes(b"changed by someone else\n")
    before = tree(register)
    with pytest.raises(InputError) as raised:
        renumber(register)
    assert str(raised.value) == RENUMBER_CHANGED
    assert tree(register) == before


def test_a_file_that_is_gone_refuses_and_writes_nothing(register: Path) -> None:
    (register / "issues" / ISSUE).unlink()
    before = tree(register)
    with pytest.raises(RegisterFsError, match="doesn't exist"):
        renumber(register)
    assert tree(register) == before


def test_a_new_id_that_already_has_a_file_is_refused(register: Path) -> None:
    (register / "risks" / "R-0002-someone-elses.yaml").write_bytes(b"id: R-0002\n")
    before = tree(register)
    with pytest.raises(RecordExistsError):
        renumber(register)
    assert tree(register) == before


def test_a_symlink_where_a_referring_file_is_refuses(
    register: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    target = tmp_path_factory.mktemp("elsewhere") / "x.yaml"
    target.write_bytes(ISSUE_BYTES)
    (register / "issues" / ISSUE).unlink()
    (register / "issues" / ISSUE).symlink_to(target)
    with pytest.raises(RegisterFsError, match="symlink"):
        renumber(register)
    assert target.read_bytes() == ISSUE_BYTES
    assert not (register / "risks" / NEW).exists()


def test_a_symlinked_folder_refuses(
    register: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    elsewhere = tmp_path_factory.mktemp("folder")
    (elsewhere / ISSUE).write_bytes(ISSUE_BYTES)
    for path in (register / "issues").iterdir():
        path.unlink()
    (register / "issues").rmdir()
    (register / "issues").symlink_to(elsewhere)
    with pytest.raises(RegisterFsError):
        renumber(register)
    assert (elsewhere / ISSUE).read_bytes() == ISSUE_BYTES
    assert not (register / "risks" / NEW).exists()


# -- a failure at each step, and Ctrl-C at each --------------------------------------------

STEPS = ("open", "write", "fsync", "replace", "unlink")
REGISTERFS_FILE = registerfs.__file__


def from_registerfs() -> bool:
    """Whether the I/O call being made is one of `renumber_record`'s. `os` is one module for
    everyone, so a patched function is also called by pytest and the coverage tool, and opening the
    register is a call from registerfs.py too; those are not steps."""
    caller = sys._getframe(2).f_code
    return caller.co_filename == REGISTERFS_FILE and caller.co_name != "open"


def count_steps(register: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    """How many calls of the I/O functions one renumbering makes."""
    calls = 0
    originals = {name: getattr(os, name) for name in STEPS}

    def counting(name: str) -> Callable[..., object]:
        def wrapper(*args: object, **kwargs: object) -> object:
            nonlocal calls
            if from_registerfs():
                calls += 1
            return originals[name](*args, **kwargs)

        return wrapper

    with monkeypatch.context() as patch:
        for name in STEPS:
            patch.setattr(f"bearing_register.registerfs.os.{name}", counting(name))
        renumber(register)
    return calls


def fail_at(monkeypatch: pytest.MonkeyPatch, number: int, error: BaseException) -> None:
    """Make the `number`th call of the I/O functions (1-based) raise `error`, once."""
    calls = 0
    originals = {name: getattr(os, name) for name in STEPS}

    def failing(name: str) -> Callable[..., object]:
        def wrapper(*args: object, **kwargs: object) -> object:
            nonlocal calls
            if from_registerfs():
                calls += 1
                if calls == number:
                    raise error
            return originals[name](*args, **kwargs)

        return wrapper

    for name in STEPS:
        monkeypatch.setattr(f"bearing_register.registerfs.os.{name}", failing(name))


@pytest.fixture
def total(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> int:
    root = tmp_path_factory.mktemp("count")
    for folder, name, data in (
        ("risks", OLD, OLD_BYTES),
        ("issues", ISSUE, ISSUE_BYTES),
        ("acceptances", ACCEPTANCE, ACCEPTANCE_BYTES),
    ):
        (root / folder).mkdir()
        (root / folder / name).write_bytes(data)
    return count_steps(root, monkeypatch)


def test_there_are_enough_steps_to_make_the_loop_below_mean_something(total: int) -> None:
    assert total >= 20


def test_a_failure_at_any_step_leaves_the_tree_as_it_was(
    register: Path, monkeypatch: pytest.MonkeyPatch, total: int
) -> None:
    before = tree(register)
    for number in range(1, total + 1):
        with monkeypatch.context() as patch:
            fail_at(patch, number, OSError("disk"))
            with pytest.raises(RegisterFsError):
                renumber(register)
        assert tree(register) == before, f"failure at step {number}"


def test_ctrl_c_at_any_step_leaves_the_tree_as_it_was(
    register: Path, monkeypatch: pytest.MonkeyPatch, total: int
) -> None:
    before = tree(register)
    for number in range(1, total + 1):
        with monkeypatch.context() as patch:
            fail_at(patch, number, KeyboardInterrupt())
            with pytest.raises(PromptCancelledError):
                renumber(register)
        assert tree(register) == before, f"Ctrl-C at step {number}"


def test_an_error_that_is_not_an_os_error_also_puts_everything_back(
    register: Path, monkeypatch: pytest.MonkeyPatch, total: int
) -> None:
    before = tree(register)
    for number in (total // 2, total):
        with monkeypatch.context() as patch:
            fail_at(patch, number, RuntimeError("bug"))
            with pytest.raises(RuntimeError):
                renumber(register)
        assert tree(register) == before, f"error at step {number}"
