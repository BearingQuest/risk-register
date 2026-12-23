import os
import re
import stat
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from _emitted import forge_emitted_for_tests, forge_rendered_for_tests
from _records import fixture_text, reload

from bearing_register import registerfs
from bearing_register.core.ids import RecordType
from bearing_register.errors import (
    InitChangedError,
    InputError,
    PromptCancelledError,
    RecordExistsError,
    RegisterExistsError,
    RegisterFsError,
)
from bearing_register.registerfs import Entry, RegisterFs
from bearing_register.scaffold import Rendered
from bearing_register.schema.risk import Risk
from bearing_register.yamlio.emitter import Emitted, emit
from bearing_register.yamlio.loader import MAX_BYTES

RISK = RecordType.RISK
NAME = "R-0001-first.yaml"
CANARY = b"hunter2-do-not-echo"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    register = tmp_path / "register"
    register.mkdir()
    return register


@pytest.fixture
def fs(root: Path) -> Iterator[RegisterFs]:
    with RegisterFs.open(root) as opened:
        yield opened


def put(root: Path, name: str, data: bytes = b"id: R-0001\n") -> Path:
    folder = root / "risks"
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    return path


def leftovers(root: Path) -> list[str]:
    return sorted(p.name for p in (root / "risks").iterdir())


# -- create and read ------------------------------------------------------------------------


def test_create_then_read_round_trips(fs: RegisterFs, root: Path) -> None:
    risk = reload(Risk, fixture_text("minimal", RISK).encode())
    written = emit(risk)
    name = fs.create_record(RISK, "R-0001", "first", written)
    assert name == NAME
    assert (root / "risks" / NAME).read_bytes() == written.content
    assert fs.read_record(RISK, NAME) == written.content
    assert reload(Risk, fs.read_record(RISK, NAME)) == risk
    assert stat.S_ISREG((root / "risks" / NAME).lstat().st_mode)


def test_create_makes_a_missing_folder(fs: RegisterFs, root: Path) -> None:
    assert not (root / "findings").exists()
    fs.create_record(RecordType.FINDING, "F-0001", "scan", forge_emitted_for_tests(b"x: 1\n"))
    assert (root / "findings" / "F-0001-scan.yaml").is_file()


def test_create_over_an_existing_file_fails_and_keeps_the_content(
    fs: RegisterFs, root: Path
) -> None:
    put(root, NAME, b"original")
    with pytest.raises(RecordExistsError):
        fs.create_record(RISK, "R-0001", "first", forge_emitted_for_tests(b"new"))
    assert (root / "risks" / NAME).read_bytes() == b"original"


def test_exclusive_create_alone_refuses_an_existing_name(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # With the same-ID scan switched off, O_EXCL is the only guard left.
    monkeypatch.setattr(RegisterFs, "_id_taken", staticmethod(lambda folder, id_text: False))
    put(root, NAME, b"original")
    with pytest.raises(RecordExistsError):
        fs.create_record(RISK, "R-0001", "first", forge_emitted_for_tests(b"new"))
    assert (root / "risks" / NAME).read_bytes() == b"original"


def test_create_refuses_an_id_that_already_has_a_file_under_another_slug(
    fs: RegisterFs, root: Path
) -> None:
    put(root, "R-0001-other-slug.yaml", b"original")
    with pytest.raises(RecordExistsError):
        fs.create_record(RISK, "R-0001", "first", forge_emitted_for_tests(b"new"))
    assert leftovers(root) == ["R-0001-other-slug.yaml"]


def test_create_checks_its_arguments_before_touching_disk(fs: RegisterFs, root: Path) -> None:
    for id_text, slug in [("I-0001", "x"), ("R-0001", "../x"), ("R-0001", "Up"), ("R-0001", "")]:
        with pytest.raises(InputError):
            fs.create_record(RISK, id_text, slug, forge_emitted_for_tests(b"x"))
    with pytest.raises(InputError):
        fs.create_record(RISK, "R-0001", "a" * 41, forge_emitted_for_tests(b"x"))
    with pytest.raises(InputError):
        fs.create_record(RISK, "R-0000", "x", forge_emitted_for_tests(b"x"))
    assert not (root / "risks").exists()


def test_create_refuses_data_the_loader_would_refuse(fs: RegisterFs, root: Path) -> None:
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.create_record(RISK, "R-0001", "x", forge_emitted_for_tests(b"x" * (MAX_BYTES + 1)))
    assert not (root / "risks").exists()
    fs.create_record(RISK, "R-0001", "x", forge_emitted_for_tests(b"x" * MAX_BYTES))


def test_a_failed_create_write_removes_the_half_written_file(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(registerfs, "_sync", broken)
    with pytest.raises(RegisterFsError, match="couldn't be written"):
        fs.create_record(RISK, "R-0001", "first", forge_emitted_for_tests(b"data"))
    assert leftovers(root) == []


# -- refusing what it must not follow -------------------------------------------------------


def test_a_symlinked_record_folder_is_refused_everywhere(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / NAME).write_bytes(CANARY)
    (root / "risks").symlink_to(outside)
    for action in (
        lambda: fs.read_record(RISK, NAME),
        lambda: fs.scan(RISK),
        lambda: fs.create_record(RISK, "R-0002", "second", forge_emitted_for_tests(b"x")),
        lambda: fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"x")),
    ):
        with pytest.raises(RegisterFsError) as caught:
            action()
        assert caught.value.code == "BRG-E004"
        assert caught.value.path == "risks"
        assert CANARY.decode() not in str(caught.value)
    assert sorted(p.name for p in outside.iterdir()) == [NAME]
    assert (outside / NAME).read_bytes() == CANARY


def test_a_dangling_symlink_where_the_folder_should_be_is_refused_not_empty(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    (root / "risks").symlink_to(tmp_path / "nowhere")
    with pytest.raises(RegisterFsError) as caught:
        fs.scan(RISK)
    assert caught.value.code == "BRG-E004"


def test_a_file_where_the_folder_should_be_is_refused(fs: RegisterFs, root: Path) -> None:
    (root / "risks").write_bytes(b"not a folder")
    with pytest.raises(RegisterFsError) as caught:
        fs.scan(RISK)
    assert caught.value.code == "BRG-E004"


def test_a_symlinked_file_is_refused_and_its_target_never_read(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_bytes(CANARY)
    (root / "risks").mkdir()
    (root / "risks" / NAME).symlink_to(secret)
    with pytest.raises(RegisterFsError) as caught:
        fs.read_record(RISK, NAME)
    assert caught.value.code == "BRG-E004"
    assert "symlink" in str(caught.value)
    assert CANARY.decode() not in str(caught.value)


def test_a_fifo_is_refused_without_waiting_for_a_writer(fs: RegisterFs, root: Path) -> None:
    (root / "risks").mkdir()
    os.mkfifo(root / "risks" / NAME)
    with pytest.raises(RegisterFsError, match="regular file") as caught:
        fs.read_record(RISK, NAME)
    assert caught.value.code == "BRG-E004"


def test_a_file_of_exactly_the_cap_is_read_and_one_byte_more_is_refused(
    fs: RegisterFs, root: Path
) -> None:
    put(root, NAME, b"x" * MAX_BYTES)
    assert len(fs.read_record(RISK, NAME)) == MAX_BYTES
    put(root, NAME, b"x" * (MAX_BYTES + 1))
    with pytest.raises(RegisterFsError, match="larger than") as caught:
        fs.read_record(RISK, NAME)
    assert caught.value.code == "BRG-E004"


def test_an_oversized_file_is_refused_before_any_byte_is_read(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(root, NAME, b"x" * (MAX_BYTES + 1))

    def no_reads(fd: int, n: int) -> bytes:
        pytest.fail("read an oversized file")

    monkeypatch.setattr(registerfs.os, "read", no_reads)
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.read_record(RISK, NAME)


def test_a_file_that_grows_after_the_size_check_is_still_cut_off(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(root, NAME, b"x" * (MAX_BYTES + 10))
    real_fstat = os.fstat

    def small(fd: int) -> os.stat_result:
        fields = list(real_fstat(fd))
        fields[stat.ST_SIZE] = 5
        return os.stat_result(tuple(fields[:10]))

    monkeypatch.setattr(registerfs.os, "fstat", small)
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.read_record(RISK, NAME)


def test_a_name_with_a_path_in_it_is_refused_before_any_io(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    (tmp_path / "R-0001-out.yaml").write_bytes(CANARY)
    for name in (
        "../R-0001-out.yaml",
        "../../x/R-0001-a.yaml",
        "/etc/passwd",
        "R-0001-a/../b.yaml",
    ):
        with pytest.raises(InputError):
            fs.read_record(RISK, name)
        with pytest.raises(InputError):
            fs.replace_record(RISK, name, forge_emitted_for_tests(b"x"))


def test_a_name_whose_id_belongs_to_another_folder_is_refused(fs: RegisterFs) -> None:
    with pytest.raises(InputError, match="match its folder"):
        fs.read_record(RISK, "I-0001-x.yaml")
    with pytest.raises(InputError, match="match its folder"):
        fs.replace_record(RISK, "I-0001-x.yaml", forge_emitted_for_tests(b"x"))


def test_reading_a_missing_record_or_folder_is_an_error(fs: RegisterFs, root: Path) -> None:
    with pytest.raises(RegisterFsError, match="doesn't exist"):
        fs.read_record(RISK, NAME)
    (root / "risks").mkdir()
    with pytest.raises(RegisterFsError, match="doesn't exist"):
        fs.read_record(RISK, NAME)


# -- replace --------------------------------------------------------------------------------


def test_replace_swaps_the_content_and_leaves_no_temp_file(fs: RegisterFs, root: Path) -> None:
    put(root, NAME, b"old")
    risk = reload(Risk, fixture_text("full", RISK).encode())
    written = emit(risk)
    fs.replace_record(RISK, NAME, written)
    assert fs.read_record(RISK, NAME) == written.content
    assert reload(Risk, fs.read_record(RISK, NAME)) == risk
    assert leftovers(root) == [NAME]


def test_replace_needs_an_existing_record(fs: RegisterFs, root: Path) -> None:
    with pytest.raises(RegisterFsError, match="doesn't exist"):
        fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"new"))
    put(root, "R-0002-other.yaml")
    with pytest.raises(RegisterFsError, match="doesn't exist"):
        fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"new"))
    assert leftovers(root) == ["R-0002-other.yaml"]


def test_replace_refuses_data_the_loader_would_refuse(fs: RegisterFs, root: Path) -> None:
    put(root, NAME, b"old")
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"x" * (MAX_BYTES + 1)))
    assert (root / "risks" / NAME).read_bytes() == b"old"


def test_a_failed_temp_write_leaves_no_temp_file_and_the_old_content(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(root, NAME, b"old")

    def broken(fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(registerfs, "_sync", broken)
    with pytest.raises(RegisterFsError, match="can't be replaced"):
        fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"new"))
    assert leftovers(root) == [NAME]
    assert (root / "risks" / NAME).read_bytes() == b"old"


def test_a_failed_rename_leaves_no_temp_file(fs: RegisterFs, root: Path) -> None:
    (root / "risks" / NAME).mkdir(parents=True)  # a directory can't be replaced by a file
    with pytest.raises(RegisterFsError, match="can't be replaced"):
        fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"new"))
    assert leftovers(root) == [NAME]


def test_an_interrupt_during_replace_also_removes_the_temp_file(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(root, NAME, b"old")

    def interrupted(fd: int) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(registerfs, "_sync", interrupted)
    with pytest.raises(KeyboardInterrupt):
        fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"new"))
    assert leftovers(root) == [NAME]


def test_replace_over_a_symlink_replaces_the_link_and_leaves_its_target_alone(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    target = tmp_path / "target.txt"
    target.write_bytes(b"target")
    (root / "risks").mkdir()
    (root / "risks" / NAME).symlink_to(target)
    fs.replace_record(RISK, NAME, forge_emitted_for_tests(b"new"))
    assert not (root / "risks" / NAME).is_symlink()
    assert (root / "risks" / NAME).read_bytes() == b"new"
    assert target.read_bytes() == b"target"


# -- scan -----------------------------------------------------------------------------------


def test_scan_reports_every_entry_with_its_kind_and_skips_nothing(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    put(root, "R-0001-a.yaml")
    (root / "risks" / "R-0002-link.yaml").symlink_to(tmp_path)
    (root / "risks" / "R-0003-dir.yaml").mkdir()
    os.mkfifo(root / "risks" / "R-0004-pipe.yaml")
    put(root, ".brg-tmp-0123456789abcdef", b"left behind")
    assert fs.scan(RISK) == [
        Entry(".brg-tmp-0123456789abcdef", "regular"),
        Entry("R-0001-a.yaml", "regular"),
        Entry("R-0002-link.yaml", "symlink"),
        Entry("R-0003-dir.yaml", "directory"),
        Entry("R-0004-pipe.yaml", "other"),
    ]


def test_a_missing_folder_scans_empty(fs: RegisterFs) -> None:
    assert fs.scan(RecordType.ACCEPTANCE) == []


# -- the root -------------------------------------------------------------------------------


def test_the_root_stays_anchored_if_its_path_is_swapped_after_opening(
    root: Path, tmp_path: Path
) -> None:
    put(root, NAME, b"original")
    with RegisterFs.open(root) as fs:
        root.rename(tmp_path / "moved")
        decoy = tmp_path / "register"
        decoy.mkdir()
        put(decoy, NAME, b"decoy")
        assert fs.read_record(RISK, NAME) == b"original"
        fs.create_record(RISK, "R-0002", "new", forge_emitted_for_tests(b"x"))
    assert (tmp_path / "moved" / "risks" / "R-0002-new.yaml").is_file()
    assert leftovers(decoy) == [NAME]


def test_a_missing_or_non_folder_root_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(RegisterFsError, match="can't be opened"):
        RegisterFs.open(tmp_path / "nope")
    (tmp_path / "file").write_bytes(b"x")
    with pytest.raises(RegisterFsError):
        RegisterFs.open(tmp_path / "file")


def test_a_symlinked_root_is_followed_once_because_the_user_chose_it(
    root: Path, tmp_path: Path
) -> None:
    put(root, NAME)
    link = tmp_path / "link-to-register"
    link.symlink_to(root)
    with RegisterFs.open(link) as fs:
        assert fs.read_record(RISK, NAME) == b"id: R-0001\n"


def test_close_is_safe_to_repeat(root: Path) -> None:
    fs = RegisterFs.open(root)
    fs.close()
    fs.close()


def test_open_register_opens_the_same_register_and_refuses_a_missing_one(
    root: Path, tmp_path: Path
) -> None:
    put(root, NAME, b"original")
    with registerfs.open_register(root) as opened:
        assert opened.read_record(RISK, NAME) == b"original"
    with pytest.raises(RegisterFsError, match="can't be opened"):
        registerfs.open_register(tmp_path / "nope")


# -- config files at the register root -----------------------------------------------------------


@pytest.mark.parametrize("name", registerfs.CONFIG_FILES)
def test_a_config_file_is_read_from_the_register_root(
    fs: RegisterFs, root: Path, name: str
) -> None:
    (root / name).write_bytes(b"mode: live\n")
    assert fs.read_config(name) == b"mode: live\n"


def test_the_config_table_is_the_three_fixed_names() -> None:
    assert registerfs.CONFIG_FILES == ("bearing.yaml", "roles.yaml", "appetite.yaml")


def test_an_absent_config_file_is_none_not_an_error(fs: RegisterFs) -> None:
    for name in registerfs.CONFIG_FILES:
        assert fs.read_config(name) is None


@pytest.mark.parametrize(
    "name",
    [
        "other.yaml",
        "bearing.yml",
        "../bearing.yaml",
        "risks/R-0001-first.yaml",
        "/etc/passwd",
        "bearing.yaml/",
        "BEARING.YAML",
        "",
    ],
)
def test_a_name_outside_the_config_table_is_refused_before_any_io(
    fs: RegisterFs, root: Path, name: str
) -> None:
    (root / "other.yaml").write_bytes(b"x: 1\n")
    with pytest.raises(InputError):
        fs.read_config(name)


def test_has_config_says_whether_the_name_is_there_without_reading_it(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    assert not any(fs.has_config(name) for name in registerfs.CONFIG_FILES)
    (root / "bearing.yaml").write_bytes(b"mode: live\n")
    (root / "roles.yaml").symlink_to(tmp_path / "nowhere.yaml")  # a dangling link is still there
    (root / "appetite.yaml").mkdir()
    assert [fs.has_config(name) for name in registerfs.CONFIG_FILES] == [True, True, True]


@pytest.mark.parametrize("name", ["other.yaml", "../bearing.yaml", "BEARING.YAML", ""])
def test_has_config_refuses_a_name_outside_the_table(fs: RegisterFs, name: str) -> None:
    with pytest.raises(InputError):
        fs.has_config(name)


def test_a_symlinked_config_file_is_refused_and_its_target_never_read(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_bytes(CANARY)
    (root / "bearing.yaml").symlink_to(secret)
    with pytest.raises(RegisterFsError) as caught:
        fs.read_config("bearing.yaml")
    assert caught.value.code == "BRG-E004"
    assert caught.value.path == "bearing.yaml"
    assert CANARY.decode() not in str(caught.value)


def test_a_dangling_config_symlink_is_refused_not_read_as_absent(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    (root / "roles.yaml").symlink_to(tmp_path / "nowhere.yaml")
    with pytest.raises(RegisterFsError) as caught:
        fs.read_config("roles.yaml")
    assert caught.value.path == "roles.yaml"


def test_a_config_fifo_is_refused_without_waiting_for_a_writer(fs: RegisterFs, root: Path) -> None:
    os.mkfifo(root / "appetite.yaml")
    with pytest.raises(RegisterFsError, match="regular file") as caught:
        fs.read_config("appetite.yaml")
    assert caught.value.code == "BRG-E004"


def test_a_config_folder_is_refused(fs: RegisterFs, root: Path) -> None:
    (root / "bearing.yaml").mkdir()
    with pytest.raises(RegisterFsError) as caught:
        fs.read_config("bearing.yaml")
    assert caught.value.code == "BRG-E004"


def test_a_config_file_of_exactly_the_cap_is_read_and_one_byte_more_is_refused(
    fs: RegisterFs, root: Path
) -> None:
    (root / "bearing.yaml").write_bytes(b"x" * MAX_BYTES)
    assert len(fs.read_config("bearing.yaml") or b"") == MAX_BYTES
    (root / "bearing.yaml").write_bytes(b"x" * (MAX_BYTES + 1))
    with pytest.raises(RegisterFsError, match="larger than") as caught:
        fs.read_config("bearing.yaml")
    assert caught.value.code == "BRG-E004"


def test_an_oversized_config_file_is_refused_before_any_byte_is_read(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / "bearing.yaml").write_bytes(b"x" * (MAX_BYTES + 1))

    def no_reads(fd: int, n: int) -> bytes:
        pytest.fail("read an oversized file")

    monkeypatch.setattr(registerfs.os, "read", no_reads)
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.read_config("bearing.yaml")


# -- only the emitter's output is written ---------------------------------------------------


def tree_of(root: Path) -> list[tuple[str, bytes | None]]:
    return sorted(
        (str(path.relative_to(root)), path.read_bytes() if path.is_file() else None)
        for path in root.rglob("*")
    )


NOT_EMITTED = [b"id: R-0001\n", bytearray(b"id: R-0001\n"), "id: R-0001\n", memoryview(b"x"), None]


@pytest.mark.parametrize("data", NOT_EMITTED, ids=lambda data: type(data).__name__)
def test_create_refuses_anything_but_emitted_and_creates_nothing(
    fs: RegisterFs, root: Path, data: object
) -> None:
    before = tree_of(root)
    with pytest.raises(InputError, match="only from the emitter"):
        fs.create_record(RISK, "R-0001", "first", data)  # type: ignore[arg-type]
    assert tree_of(root) == before
    assert not (root / "risks").exists()


@pytest.mark.parametrize("data", NOT_EMITTED, ids=lambda data: type(data).__name__)
def test_replace_refuses_anything_but_emitted_and_changes_nothing(
    fs: RegisterFs, root: Path, data: object
) -> None:
    put(root, NAME, b"original")
    before = tree_of(root)
    with pytest.raises(InputError, match="only from the emitter"):
        fs.replace_record(RISK, NAME, data)  # type: ignore[arg-type]
    assert tree_of(root) == before


def test_the_refusal_comes_before_the_name_and_the_folder_are_looked_at(
    fs: RegisterFs, root: Path
) -> None:
    with pytest.raises(InputError, match="only from the emitter"):
        fs.create_record(RISK, "not-an-id", "BAD SLUG", b"x")  # type: ignore[arg-type]
    with pytest.raises(InputError, match="only from the emitter"):
        fs.replace_record(RISK, "not-a-name", b"x")  # type: ignore[arg-type]
    assert tree_of(root) == []


# -- the config writer and the writers for a new register (`brg init`) -----------------------

CONFIGS = [
    ("bearing.yaml", b"mode: live\n"),
    ("roles.yaml", b"roles: {}\n"),
    ("appetite.yaml", b"default: {}\n"),
]
TEXTS = [
    (".github/workflows/bearing.yml", "name: Bearing register\n"),
    (".github/CODEOWNERS", "/roles.yaml @alice\n"),
    (".github/pull_request_template.md", "## What changed\n"),
]
FOLDERS = ["acceptances", "controls", "findings", "issues", "risks"]
NOT_RENDERED = [b"x", bytearray(b"x"), "x", memoryview(b"x"), None, forge_emitted_for_tests(b"x")]


def new_register_args() -> tuple[list[tuple[str, Emitted]], list[tuple[str, Rendered]]]:
    return (
        [(name, forge_emitted_for_tests(data)) for name, data in CONFIGS],
        [(name, forge_rendered_for_tests(text)) for name, text in TEXTS],
    )


def snapshot(root: Path) -> list[tuple[str, str]]:
    """Every path under `root`: folders, files with their bytes, symlinks with their target."""
    found: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*")):
        name = str(path.relative_to(root))
        if path.is_symlink():
            found.append((name, f"-> {os.readlink(path)}"))
        elif path.is_dir():
            found.append((name, "dir"))
        else:
            found.append((name, path.read_bytes().decode("utf-8", "replace")))
    return found


def test_create_config_writes_the_file_and_refuses_to_overwrite_it(
    fs: RegisterFs, root: Path
) -> None:
    fs.create_config("roles.yaml", forge_emitted_for_tests(b"roles: {}\n"))
    path = root / "roles.yaml"
    assert path.read_bytes() == b"roles: {}\n"
    assert stat.S_IMODE(path.lstat().st_mode) == 0o644
    with pytest.raises(RegisterExistsError, match=re.escape("roles.yaml")):
        fs.create_config("roles.yaml", forge_emitted_for_tests(b"other\n"))
    assert path.read_bytes() == b"roles: {}\n"


def test_create_config_follows_no_symlink_and_a_dangling_one_counts_as_there(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.yaml"
    outside.write_bytes(b"keep\n")
    (root / "bearing.yaml").symlink_to(outside)
    (root / "roles.yaml").symlink_to(tmp_path / "nowhere.yaml")
    for name in ("bearing.yaml", "roles.yaml"):
        with pytest.raises(RegisterExistsError):
            fs.create_config(name, forge_emitted_for_tests(b"x\n"))
    assert outside.read_bytes() == b"keep\n"
    assert not (tmp_path / "nowhere.yaml").exists()


@pytest.mark.parametrize("name", ["", "other.yaml", "../bearing.yaml", "bearing.yaml/", "risks/R"])
def test_create_config_takes_only_the_three_config_names(
    fs: RegisterFs, root: Path, name: str
) -> None:
    with pytest.raises(InputError, match="config file name"):
        fs.create_config(name, forge_emitted_for_tests(b"x\n"))
    assert snapshot(root) == []


@pytest.mark.parametrize("data", NOT_EMITTED, ids=lambda data: type(data).__name__)
def test_create_config_refuses_anything_but_emitted_and_creates_nothing(
    fs: RegisterFs, root: Path, data: object
) -> None:
    with pytest.raises(InputError, match="only from the emitter"):
        fs.create_config("bearing.yaml", data)  # type: ignore[arg-type]
    assert snapshot(root) == []


def test_create_config_refuses_a_file_over_the_size_limit(fs: RegisterFs, root: Path) -> None:
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.create_config("bearing.yaml", forge_emitted_for_tests(b"x" * (MAX_BYTES + 1)))
    assert snapshot(root) == []


def test_create_config_removes_a_file_it_could_not_finish(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full_disk(fd: int, data: bytes) -> None:
        raise OSError(28, "no space")

    monkeypatch.setattr(registerfs, "_write_all", full_disk)
    with pytest.raises(RegisterFsError, match="couldn't be written"):
        fs.create_config("bearing.yaml", forge_emitted_for_tests(b"x\n"))
    assert snapshot(root) == []


def test_create_scaffold_file_makes_the_github_folders_and_keeps_what_is_in_them(
    fs: RegisterFs, root: Path
) -> None:
    (root / ".github").mkdir()
    (root / ".github" / "FUNDING.yml").write_text("keep\n")
    fs.create_scaffold_file(".github/workflows/bearing.yml", forge_rendered_for_tests("a: 1\n"))
    fs.create_scaffold_file(".github/CODEOWNERS", forge_rendered_for_tests("/x @y\n"))
    assert (root / ".github/workflows/bearing.yml").read_text() == "a: 1\n"
    assert (root / ".github/CODEOWNERS").read_text() == "/x @y\n"
    assert (root / ".github/FUNDING.yml").read_text() == "keep\n"
    with pytest.raises(RegisterExistsError):
        fs.create_scaffold_file(".github/CODEOWNERS", forge_rendered_for_tests("other\n"))
    assert (root / ".github/CODEOWNERS").read_text() == "/x @y\n"


@pytest.mark.parametrize("data", NOT_RENDERED, ids=lambda data: type(data).__name__)
def test_create_scaffold_file_refuses_anything_but_rendered_and_creates_nothing(
    fs: RegisterFs, root: Path, data: object
) -> None:
    with pytest.raises(InputError, match="render function"):
        fs.create_scaffold_file(".github/CODEOWNERS", data)  # type: ignore[arg-type]
    assert snapshot(root) == []


@pytest.mark.parametrize("name", ["CODEOWNERS", ".github", "../CODEOWNERS", ".github/other", ""])
def test_create_scaffold_file_takes_only_its_three_names(
    fs: RegisterFs, root: Path, name: str
) -> None:
    with pytest.raises(InputError, match="brg init writes"):
        fs.create_scaffold_file(name, forge_rendered_for_tests("x"))
    assert snapshot(root) == []


def test_create_scaffold_file_follows_no_symlinked_github_folder(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / ".github").symlink_to(elsewhere)
    with pytest.raises(RegisterFsError, match="symlink"):
        fs.create_scaffold_file(".github/CODEOWNERS", forge_rendered_for_tests("x"))
    assert list(elsewhere.iterdir()) == []


def test_create_scaffold_file_removes_the_folders_it_made_when_the_file_fails(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full_disk(fd: int, data: bytes) -> None:
        raise OSError(28, "no space")

    monkeypatch.setattr(registerfs, "_write_all", full_disk)
    with pytest.raises(RegisterFsError):
        fs.create_scaffold_file(".github/workflows/bearing.yml", forge_rendered_for_tests("x"))
    assert snapshot(root) == []


def test_nothing_is_taken_in_an_empty_folder(fs: RegisterFs) -> None:
    assert fs.existing_targets() == []
    fs.require_free_targets()


def test_every_target_is_found_when_it_is_there(fs: RegisterFs, root: Path) -> None:
    for name, _ in CONFIGS:
        (root / name).write_text("x")
    for folder in FOLDERS:
        (root / folder).mkdir()
    for name, _ in TEXTS:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("x")
    assert fs.existing_targets() == [
        "bearing.yaml",
        "roles.yaml",
        "appetite.yaml",
        "risks",
        "issues",
        "findings",
        "controls",
        "acceptances",
        *[name for name, _ in TEXTS],
    ]
    with pytest.raises(RegisterExistsError, match=re.escape("bearing.yaml, roles.yaml")):
        fs.require_free_targets()


@pytest.mark.parametrize("name", [name for name, _ in CONFIGS])
def test_a_symlink_or_a_dangling_symlink_counts_as_a_taken_config_file(
    fs: RegisterFs, root: Path, tmp_path: Path, name: str
) -> None:
    (root / name).symlink_to(tmp_path / "nowhere")
    assert fs.existing_targets() == [name]


def test_an_existing_empty_github_folder_is_free_but_a_file_or_symlink_there_is_not(
    fs: RegisterFs, root: Path, tmp_path: Path
) -> None:
    (root / ".github").mkdir()
    (root / ".github" / "workflows").mkdir()
    assert fs.existing_targets() == []
    (root / ".github" / "workflows").rmdir()
    (root / ".github" / "workflows").symlink_to(tmp_path)
    assert fs.existing_targets() == [".github/workflows"]
    (root / ".github" / "workflows").unlink()
    (root / ".github").rmdir()
    (root / ".github").write_text("not a folder")
    assert fs.existing_targets() == [".github"]
    (root / ".github").unlink()
    (root / ".github").symlink_to(tmp_path)
    assert fs.existing_targets() == [".github"]


def test_a_new_register_is_written_in_full(fs: RegisterFs, root: Path) -> None:
    configs, texts = new_register_args()
    fs.create_new_register(configs, texts)
    for name, data in CONFIGS:
        assert (root / name).read_bytes() == data
        assert stat.S_IMODE((root / name).lstat().st_mode) == 0o644
    for name, text in TEXTS:
        assert (root / name).read_text() == text
    for folder in FOLDERS:
        assert (root / folder).is_dir()
        assert list((root / folder).iterdir()) == []
        assert stat.S_IMODE((root / folder).lstat().st_mode) == 0o755
    assert sorted(path.name for path in root.iterdir()) == sorted(
        [*FOLDERS, *[name for name, _ in CONFIGS], ".github"]
    )
    assert fs.existing_targets() == [
        *[name for name, _ in CONFIGS],
        *[folder for folder in ("risks", "issues", "findings", "controls", "acceptances")],
        *[name for name, _ in TEXTS],
    ]


def test_a_second_run_changes_nothing_and_names_what_is_there(fs: RegisterFs, root: Path) -> None:
    configs, texts = new_register_args()
    fs.create_new_register(configs, texts)
    before = snapshot(root)
    with pytest.raises(RegisterExistsError, match=re.escape("bearing.yaml")):
        fs.create_new_register(configs, texts)
    assert snapshot(root) == before


def test_the_second_check_refuses_a_target_that_appeared_after_the_first(
    fs: RegisterFs, root: Path
) -> None:
    """The caller checked once, before its questions; the writer checks again before it creates
    anything, so a late file is a plain refusal and not a half-written register."""
    (root / "roles.yaml").write_text("someone else's\n")
    before = snapshot(root)
    with pytest.raises(RegisterExistsError, match=re.escape("roles.yaml")) as caught:
        fs.create_new_register(*new_register_args())
    assert not isinstance(caught.value, InitChangedError)
    assert snapshot(root) == before


def test_a_file_that_appears_after_the_second_check_is_never_overwritten_and_undoes_the_run(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / ".github").mkdir()
    (root / ".github" / "FUNDING.yml").write_text("keep\n")
    (root / "appetite.yaml").write_text("someone else's\n")
    before = snapshot(root)
    monkeypatch.setattr(RegisterFs, "require_free_targets", lambda self: None)
    with pytest.raises(InitChangedError, match=re.escape("appetite.yaml")):
        fs.create_new_register(*new_register_args())
    assert snapshot(root) == before


def test_a_folder_that_appears_after_the_second_check_is_refused_and_undone(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / "findings").mkdir()
    before = snapshot(root)
    monkeypatch.setattr(RegisterFs, "require_free_targets", lambda self: None)
    with pytest.raises(InitChangedError, match="findings"):
        fs.create_new_register(*new_register_args())
    assert snapshot(root) == before


def test_a_symlinked_github_folder_that_appears_after_the_check_is_not_followed(
    fs: RegisterFs, root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / ".github").symlink_to(elsewhere)
    before = snapshot(root)
    monkeypatch.setattr(RegisterFs, "require_free_targets", lambda self: None)
    with pytest.raises(RegisterFsError, match="symlink"):
        fs.create_new_register(*new_register_args())
    assert list(elsewhere.iterdir()) == []
    assert snapshot(root) == before


# Each step the writer takes: three config files, five record folders, then the three text files,
# each reaching its folder first (`.github` and `.github/workflows` for the first, `.github` for the
# other two). A failure at any one of them must leave the folder as it was.
STEPS = 3 + 5 + 3 + 2 + 2  # 15; a 16th step would never run, and the test would say so


def fail_at(monkeypatch: pytest.MonkeyPatch, step: int, error: BaseException) -> None:
    """Make the `step`th create (1-based, folders and files together) raise `error`."""
    count = {"n": 0}
    real_file = RegisterFs._create_file
    real_folder = RegisterFs._make_folder

    def wrap(real: Callable[..., Any]) -> Callable[..., Any]:
        def inner(*args: Any, **kwargs: Any) -> Any:
            count["n"] += 1
            if count["n"] == step:
                raise error
            return real(*args, **kwargs)

        return inner

    monkeypatch.setattr(RegisterFs, "_create_file", staticmethod(wrap(real_file)))
    monkeypatch.setattr(RegisterFs, "_make_folder", staticmethod(wrap(real_folder)))


@pytest.mark.parametrize("existing_github", [False, True], ids=["no .github", "has .github"])
@pytest.mark.parametrize("step", range(1, STEPS + 1))
def test_a_failure_at_any_step_removes_everything_this_run_made(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch, step: int, existing_github: bool
) -> None:
    (root / "README.md").write_text("mine\n")
    if existing_github:
        (root / ".github").mkdir()
        (root / ".github" / "FUNDING.yml").write_text("keep\n")
    before = snapshot(root)
    fail_at(monkeypatch, step, RegisterFsError("x", "can't be created"))
    with pytest.raises(RegisterFsError, match="can't be created"):
        fs.create_new_register(*new_register_args())
    assert snapshot(root) == before


@pytest.mark.parametrize("step", range(1, STEPS + 1))
def test_ctrl_c_at_any_step_undoes_the_run_and_is_a_cancelled_prompt(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch, step: int
) -> None:
    before = snapshot(root)
    fail_at(monkeypatch, step, KeyboardInterrupt())
    with pytest.raises(PromptCancelledError, match="nothing was written"):
        fs.create_new_register(*new_register_args())
    assert snapshot(root) == before


def test_a_failed_write_in_the_middle_removes_the_files_already_made(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = {"n": 0}
    real = registerfs._write_all

    def full_after_four(fd: int, data: bytes) -> None:
        calls["n"] += 1
        if calls["n"] == 5:
            raise OSError(28, "no space")
        real(fd, data)

    monkeypatch.setattr(registerfs, "_write_all", full_after_four)
    with pytest.raises(RegisterFsError, match="couldn't be written"):
        fs.create_new_register(*new_register_args())
    assert snapshot(root) == []


@pytest.mark.parametrize("data", NOT_EMITTED, ids=lambda data: type(data).__name__)
def test_a_new_register_refuses_a_config_that_is_not_emitted_and_creates_nothing(
    fs: RegisterFs, root: Path, data: object
) -> None:
    configs, texts = new_register_args()
    configs[1] = ("roles.yaml", data)  # type: ignore[assignment]
    with pytest.raises(InputError, match="only from the emitter"):
        fs.create_new_register(configs, texts)
    assert snapshot(root) == []


@pytest.mark.parametrize("data", NOT_RENDERED, ids=lambda data: type(data).__name__)
def test_a_new_register_refuses_a_text_that_is_not_rendered_and_creates_nothing(
    fs: RegisterFs, root: Path, data: object
) -> None:
    configs, texts = new_register_args()
    texts[2] = (".github/CODEOWNERS", data)  # type: ignore[assignment]
    with pytest.raises(InputError, match="render function"):
        fs.create_new_register(configs, texts)
    assert snapshot(root) == []


def test_a_new_register_writes_only_its_own_names_and_nothing_over_the_limit(
    fs: RegisterFs, root: Path
) -> None:
    configs, texts = new_register_args()
    with pytest.raises(InputError, match="only its own files"):
        fs.create_new_register([("evil.yaml", configs[0][1])], texts)
    with pytest.raises(InputError, match="only its own files"):
        fs.create_new_register(configs, [(".github/other", texts[0][1])])
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.create_new_register(
            [("bearing.yaml", forge_emitted_for_tests(b"x" * (MAX_BYTES + 1)))], texts
        )
    with pytest.raises(RegisterFsError, match="larger than"):
        fs.create_new_register(
            configs, [(texts[0][0], forge_rendered_for_tests("x" * (MAX_BYTES + 1)))]
        )
    assert snapshot(root) == []


# -- errors the filesystem can raise while writing a new register ----------------------------


@pytest.fixture
def locked_root(root: Path) -> Iterator[Path]:
    """A register folder that can be opened but not written to or searched."""
    root.chmod(0o555)
    yield root
    root.chmod(0o755)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_a_root_that_cannot_be_written_to_is_refused_with_nothing_changed(
    fs: RegisterFs, locked_root: Path
) -> None:
    with pytest.raises(RegisterFsError, match=re.escape("bearing.yaml: can't be created")):
        fs.create_new_register(*new_register_args())
    with pytest.raises(RegisterFsError, match=re.escape("bearing.yaml: can't be created")):
        fs.create_config("bearing.yaml", forge_emitted_for_tests(b"x\n"))
    assert snapshot(locked_root) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_a_github_folder_that_cannot_be_made_is_refused(fs: RegisterFs, locked_root: Path) -> None:
    with pytest.raises(RegisterFsError, match=re.escape(".github: can't be created")):
        fs.create_scaffold_file(".github/CODEOWNERS", forge_rendered_for_tests("x"))
    assert snapshot(locked_root) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_a_github_folder_that_cannot_be_opened_counts_as_in_the_way(
    fs: RegisterFs, root: Path
) -> None:
    (root / ".github").mkdir()
    (root / ".github").chmod(0)
    try:
        assert fs.existing_targets() == [".github"]
    finally:
        (root / ".github").chmod(0o755)


def test_a_path_that_cannot_be_looked_at_counts_as_in_the_way(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.stat

    def refuse_github(path: Any, *args: Any, **kwargs: Any) -> Any:
        if path == ".github":
            raise PermissionError
        return real(path, *args, **kwargs)

    monkeypatch.setattr(registerfs.os, "stat", refuse_github)
    assert fs.existing_targets() == [".github"]


def test_an_undo_that_cannot_remove_a_file_does_not_hide_the_error_that_started_it(
    fs: RegisterFs, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail_at(monkeypatch, 5, RegisterFsError("x", "the failure that started it"))

    def cannot_unlink(*args: Any, **kwargs: Any) -> None:
        raise PermissionError

    monkeypatch.setattr(registerfs.os, "unlink", cannot_unlink)
    with pytest.raises(RegisterFsError, match="the failure that started it"):
        fs.create_new_register(*new_register_args())
