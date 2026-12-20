import os
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest
from _emitted import forge_emitted_for_tests
from _records import fixture_text, reload

from bearing_register import registerfs
from bearing_register.core.ids import RecordType
from bearing_register.errors import InputError, RecordExistsError, RegisterFsError
from bearing_register.registerfs import Entry, RegisterFs
from bearing_register.schema.risk import Risk
from bearing_register.yamlio.emitter import emit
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
