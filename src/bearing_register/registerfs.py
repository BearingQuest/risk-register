"""The one place that reads and writes register files. POSIX only (macOS and Linux).

Every access works through directory file descriptors: the register root is resolved
once and opened as a directory; each record folder is opened relative to it with
O_NOFOLLOW, and each file relative to its folder with O_NOFOLLOW (the three config files
are opened relative to the root the same way). A symlinked folder or
file is refused, and a path swapped for a symlink between a check and its use can't
redirect an access, because nothing is looked up by path a second time. Paths are built
only from the fixed folder table plus a file name that passed `parse_record_filename`,
never from user path text. Messages name the relative path, never file content.
"""

from __future__ import annotations

import contextlib
import errno
import os
import secrets
import stat
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Literal, Self

from bearing_register.core.ids import RecordType, parse_id
from bearing_register.core.slug import EXTENSION, SLUG_MAX, SLUG_PATTERN, parse_record_filename
from bearing_register.errors import (
    InitChangedError,
    InputError,
    PromptCancelledError,
    RecordExistsError,
    RegisterExistsError,
    RegisterFsError,
)
from bearing_register.scaffold import Rendered
from bearing_register.yamlio.emitter import Emitted
from bearing_register.yamlio.loader import MAX_BYTES

UNSAFE_FILE = "BRG-E004"
RENUMBER_CHANGED = (
    "a record file changed while brg was working; nothing was written. Run brg renumber again"
)

# The config files at the register root. A fixed table: nothing else is read from the root.
CONFIG_FILES = ("bearing.yaml", "roles.yaml", "appetite.yaml")

# The text files `brg init` writes, with the folders they sit in. A fixed table: no path is built
# from input.
SCAFFOLD_FILES = (
    ".github/workflows/bearing.yml",
    ".github/CODEOWNERS",
    ".github/pull_request_template.md",
)

_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
# O_NONBLOCK: opening a FIFO for reading would otherwise wait for a writer forever.
_READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY
_CREATE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
_FILE_MODE = 0o644
_FOLDER_MODE = 0o755
_TEMP_PREFIX = ".brg-tmp-"
_CHUNK = 64 * 1024

EntryKind = Literal["regular", "symlink", "directory", "other"]


@dataclass(frozen=True)
class Entry:
    name: str
    kind: EntryKind


@dataclass(frozen=True)
class Rewrite:
    """One record file `renumber_record` changes: the bytes it must still hold, and what it becomes.
    For the renumbered record itself, `data` is the content of its new file."""

    record_type: RecordType
    filename: str
    before: bytes = field(repr=False)
    data: Emitted = field(repr=False)


@dataclass(frozen=True)
class _Step:
    """One change `renumber_record` may have to take back: a file it replaced (put `before` back)
    or removed (make it again)."""

    kind: Literal["replaced", "removed"]
    record_type: RecordType
    filename: str
    before: bytes = field(repr=False)


def _require_emitted(data: object) -> Emitted:
    """Refuse anything `emit` didn't make, before any file or folder is touched. The writers are
    typed `Emitted`, so mypy catches a caller that passes bytes; this covers untyped callers."""
    if not isinstance(data, Emitted):
        raise InputError("a register file is written only from the emitter's output")
    return data


def _require_rendered(data: object) -> Rendered:
    """As `_require_emitted`, for the text files `brg init` writes."""
    if not isinstance(data, Rendered):
        raise InputError("a register file is written only from a render function's output")
    return data


# What one `create_new_register` made, in order: (path from the root, is a folder).
type Journal = list[tuple[str, bool]]


def _sync(fd: int) -> None:
    os.fsync(fd)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def _unlink_quietly(folder: int, name: str) -> None:
    with contextlib.suppress(OSError):
        os.unlink(name, dir_fd=folder)


def _kind(entry: os.DirEntry[str]) -> EntryKind:
    if entry.is_symlink():
        return "symlink"
    if entry.is_dir(follow_symlinks=False):
        return "directory"
    if entry.is_file(follow_symlinks=False):
        return "regular"
    return "other"


def _check_size(path: str, content: bytes) -> None:
    if len(content) > MAX_BYTES:
        raise RegisterFsError(path, f"would be larger than {MAX_BYTES // 1024} KiB")


def _check_name(record_type: RecordType, filename: str) -> None:
    id_text, _ = parse_record_filename(filename)
    if parse_id(id_text).prefix != record_type.prefix:
        raise InputError("the ID in a record file name must match its folder")


class RegisterFs:
    """Access to one register's record folders. Use as a context manager."""

    def __init__(self, root_fd: int) -> None:
        self._root = root_fd

    @classmethod
    def open(cls, root: Path) -> Self:
        """Resolve the root once and hold it open. Raises RegisterFsError if it can't be."""
        try:
            return cls(os.open(Path(root).resolve(strict=True), os.O_RDONLY | os.O_DIRECTORY))
        except OSError:
            raise RegisterFsError(".", "the register folder can't be opened") from None

    def close(self) -> None:
        with contextlib.suppress(OSError):
            os.close(self._root)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- folders -----------------------------------------------------------------------

    def _open_folder(self, record_type: RecordType, *, create: bool = False) -> int:
        """Open a record folder without following a symlink. FileNotFoundError if absent."""
        name = record_type.folder
        if create:
            try:
                os.mkdir(name, _FOLDER_MODE, dir_fd=self._root)
            except FileExistsError:
                pass
            except OSError:
                raise RegisterFsError(name, "can't be created") from None
        try:
            return os.open(name, _DIR_FLAGS, dir_fd=self._root)
        except FileNotFoundError:
            if self._exists(name):  # a dangling symlink
                raise self._refused_folder(name) from None
            raise
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.ENOTDIR):
                raise self._refused_folder(name) from None
            raise RegisterFsError(name, "can't be opened") from None

    def _exists(self, name: str) -> bool:
        try:
            os.stat(name, dir_fd=self._root, follow_symlinks=False)
        except OSError:
            return False
        return True

    @staticmethod
    def _refused_folder(name: str) -> RegisterFsError:
        return RegisterFsError(
            name, "is a symlink or not a folder, and brg doesn't follow symlinks", UNSAFE_FILE
        )

    # -- reading -----------------------------------------------------------------------

    def read_record(self, record_type: RecordType, filename: str) -> bytes:
        """The bytes of one record file. Refuses symlinks, non-regular and oversized files."""
        _check_name(record_type, filename)
        path = f"{record_type.folder}/{filename}"
        try:
            folder = self._open_folder(record_type)
        except FileNotFoundError:
            raise RegisterFsError(path, "doesn't exist") from None
        try:
            return self._read_file(folder, filename, path)
        finally:
            os.close(folder)

    def has_config(self, name: str) -> bool:
        """Whether one config file's name is there at the register root, whatever it is (a symlink
        counts: reading it is refused, and that is `read_config`'s to say). `name` must be in
        `CONFIG_FILES`."""
        if name not in CONFIG_FILES:
            raise InputError("that isn't a config file name")
        return self._exists(name)

    def read_config(self, name: str) -> bytes | None:
        """The bytes of one config file at the register root, or None if there isn't one.

        `name` must be in `CONFIG_FILES`; no path is built from user text. The same refusals
        as `read_record`: a symlink (even a dangling one), a non-regular or oversized file
        raises `RegisterFsError`.
        """
        if name not in CONFIG_FILES:
            raise InputError("that isn't a config file name")
        if not self._exists(name):
            return None
        return self._read_file(self._root, name, name)

    @staticmethod
    def _read_file(folder: int, filename: str, path: str) -> bytes:
        try:
            fd = os.open(filename, _READ_FLAGS, dir_fd=folder)
        except FileNotFoundError:
            raise RegisterFsError(path, "doesn't exist") from None
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise RegisterFsError(
                    path, "is a symlink, and brg doesn't follow symlinks", UNSAFE_FILE
                ) from None
            raise RegisterFsError(path, "can't be opened") from None
        too_big = RegisterFsError(path, f"is larger than {MAX_BYTES // 1024} KiB", UNSAFE_FILE)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise RegisterFsError(path, "isn't a regular file", UNSAFE_FILE)
            if info.st_size > MAX_BYTES:
                raise too_big
            # Stop one byte past the cap in case the file grew after the fstat.
            chunks: list[bytes] = []
            total = 0
            while total <= MAX_BYTES:
                chunk = os.read(fd, min(_CHUNK, MAX_BYTES + 1 - total))
                if not chunk:
                    return b"".join(chunks)
                chunks.append(chunk)
                total += len(chunk)
            raise too_big
        except OSError:
            raise RegisterFsError(path, "can't be read") from None
        finally:
            os.close(fd)

    def scan(self, record_type: RecordType) -> list[Entry]:
        """Everything in a record folder, by name, without following symlinks.

        Nothing is skipped: odd entries come back with their kind so lint can report
        them (BRG-E004). A missing folder is empty. A symlinked folder raises.
        """
        try:
            folder = self._open_folder(record_type)
        except FileNotFoundError:
            return []
        try:
            with os.scandir(folder) as entries:
                found = [Entry(entry.name, _kind(entry)) for entry in entries]
        finally:
            os.close(folder)
        return sorted(found, key=lambda entry: entry.name)

    # -- writing -----------------------------------------------------------------------

    def create_record(self, record_type: RecordType, id_text: str, slug: str, data: Emitted) -> str:
        """Create R-0042-slug.yaml, failing if the ID already has a file. Returns its name."""
        content = _require_emitted(data).content
        if parse_id(id_text).prefix != record_type.prefix:
            raise InputError("the ID of a record must match its folder")
        if len(slug) > SLUG_MAX or not SLUG_PATTERN.fullmatch(slug):
            raise InputError("a slug is lower-case letters, digits and hyphens, at most 40 long")
        filename = f"{id_text}-{slug}{EXTENSION}"
        path = f"{record_type.folder}/{filename}"
        if len(content) > MAX_BYTES:
            raise RegisterFsError(path, f"would be larger than {MAX_BYTES // 1024} KiB")
        folder = self._open_folder(record_type, create=True)
        try:
            if self._id_taken(folder, id_text):
                raise RecordExistsError(path, "a record with this ID already exists")
            try:
                fd = os.open(filename, _CREATE_FLAGS, _FILE_MODE, dir_fd=folder)
            except FileExistsError:
                raise RecordExistsError(path, "already exists") from None
            except OSError:
                raise RegisterFsError(path, "can't be created") from None
            try:
                _write_all(fd, content)
                _sync(fd)
            except OSError:
                _unlink_quietly(folder, filename)
                raise RegisterFsError(path, "couldn't be written") from None
            finally:
                os.close(fd)
            _sync(folder)
        finally:
            os.close(folder)
        return filename

    @staticmethod
    def _id_taken(folder: int, id_text: str) -> bool:
        with os.scandir(folder) as entries:
            return any(entry.name.startswith(f"{id_text}-") for entry in entries)

    def replace_record(self, record_type: RecordType, filename: str, data: Emitted) -> None:
        """Replace an existing record file atomically. A symlink there is replaced, not followed."""
        content = _require_emitted(data).content
        _check_name(record_type, filename)
        path = f"{record_type.folder}/{filename}"
        if len(content) > MAX_BYTES:
            raise RegisterFsError(path, f"would be larger than {MAX_BYTES // 1024} KiB")
        try:
            folder = self._open_folder(record_type)
        except FileNotFoundError:
            raise RegisterFsError(path, "doesn't exist") from None
        try:
            self._replace_file(folder, filename, path, content)
        finally:
            os.close(folder)

    @staticmethod
    def _replace_file(folder: int, filename: str, path: str, content: bytes) -> None:
        """Replace a file that is there with `content`: a temp file in the same folder, then an
        atomic rename over it."""
        try:
            os.stat(filename, dir_fd=folder, follow_symlinks=False)
        except OSError:
            raise RegisterFsError(path, "doesn't exist") from None
        temp = f"{_TEMP_PREFIX}{secrets.token_hex(8)}"
        try:
            fd = os.open(temp, _CREATE_FLAGS, _FILE_MODE, dir_fd=folder)
        except OSError:
            raise RegisterFsError(path, "can't be replaced") from None
        try:
            try:
                _write_all(fd, content)
                _sync(fd)
            finally:
                os.close(fd)
            os.replace(temp, filename, src_dir_fd=folder, dst_dir_fd=folder)
        except BaseException as error:
            _unlink_quietly(folder, temp)
            if isinstance(error, OSError):
                raise RegisterFsError(path, "can't be replaced") from None
            raise
        _sync(folder)

    # -- renumbering a record (`brg renumber`) -----------------------------------------

    def renumber_record(self, old: Rewrite, new_filename: str, rewrites: Sequence[Rewrite]) -> None:
        """Give a record a new ID: create `new_filename` with `old.data`, replace each file in
        `rewrites` (the records that refer to it), then remove the old file. All of it or none.

        Everything is checked in memory first: every item must be an `Emitted`, every name must
        pass `parse_record_filename`, nothing may be too large, and no file may appear twice. Then
        every file named is read again, and if any holds other bytes than its `before` the call
        raises `InputError` and writes nothing. The new file is made first (O_EXCL, no symlink
        followed, refused if the new ID has a file) and the old one is removed last, so a record is
        always on disk.

        If anything fails, including Ctrl-C, what this call did is undone newest first: the old file
        is made again, each replaced file gets its `before` bytes back, the new file is removed.
        Undoing is best effort, as in `create_new_register`. A kill between making the new file and
        removing the old one leaves the same record in both files under two different IDs, so
        BRG-E105 does not fire: lint may show only a W120 warning (and BRG-E106 on the old file when
        the ID was a clash). The recovery is to delete the old file by hand; running `brg renumber`
        again would make a second copy under the next ID.
        """
        record_type = old.record_type
        new_content = _require_emitted(old.data).content
        changes = [(item, _require_emitted(item.data).content) for item in rewrites]
        _check_name(record_type, old.filename)
        _check_name(record_type, new_filename)
        old_id, _ = parse_record_filename(old.filename)
        new_id, _ = parse_record_filename(new_filename)
        if old_id == new_id:
            raise InputError("a renumbered record needs a new ID")
        new_path = f"{record_type.folder}/{new_filename}"
        _check_size(new_path, new_content)
        seen = {(record_type, old.filename)}
        for item, content in changes:
            _check_name(item.record_type, item.filename)
            key = (item.record_type, item.filename)
            if key in seen:
                raise InputError("a record file can be changed only once in one renumbering")
            seen.add(key)
            _check_size(f"{item.record_type.folder}/{item.filename}", content)
        made: Journal = []
        undone: list[_Step] = []
        try:
            for item in (old, *rewrites):
                if self.read_record(item.record_type, item.filename) != item.before:
                    raise InputError(RENUMBER_CHANGED)
            self._create_new_record(record_type, new_id, new_filename, new_content, made)
            for item, content in changes:
                undone.append(_Step("replaced", item.record_type, item.filename, item.before))
                self._replace_record_bytes(item.record_type, item.filename, content)
            undone.append(_Step("removed", record_type, old.filename, old.before))
            self._remove_record(record_type, old.filename)
        except KeyboardInterrupt:
            self._undo_renumber(made, undone)
            raise PromptCancelledError("cancelled; nothing was written") from None
        except OSError:
            self._undo_renumber(made, undone)
            raise RegisterFsError(
                f"{record_type.folder}/{old.filename}",
                "couldn't be renumbered; nothing was changed",
            ) from None
        except BaseException:
            self._undo_renumber(made, undone)
            raise

    def _create_new_record(
        self, record_type: RecordType, id_text: str, filename: str, content: bytes, made: Journal
    ) -> None:
        path = f"{record_type.folder}/{filename}"
        folder = self._open_folder(record_type)
        try:
            if self._id_taken(folder, id_text):
                raise RecordExistsError(path, "a record with this ID already exists")
            self._create_file(folder, filename, path, content, made)
        finally:
            os.close(folder)

    def _replace_record_bytes(self, record_type: RecordType, filename: str, content: bytes) -> None:
        path = f"{record_type.folder}/{filename}"
        try:
            folder = self._open_folder(record_type)
        except FileNotFoundError:
            raise RegisterFsError(path, "doesn't exist") from None
        try:
            self._replace_file(folder, filename, path, content)
        finally:
            os.close(folder)

    def _remove_record(self, record_type: RecordType, filename: str) -> None:
        path = f"{record_type.folder}/{filename}"
        try:
            folder = self._open_folder(record_type)
        except FileNotFoundError:
            raise RegisterFsError(path, "doesn't exist") from None
        try:
            try:
                os.unlink(filename, dir_fd=folder)
            except OSError:
                raise RegisterFsError(path, "can't be removed") from None
            _sync(folder)
        finally:
            os.close(folder)

    def _undo_renumber(self, made: Journal, steps: list[_Step]) -> None:
        """Put back what `renumber_record` changed, newest first, then remove the new file. A step
        is recorded before it is tried, so putting back a file that was never changed is harmless,
        and a failure here is ignored so the error that started it is the one the caller sees."""
        for step in reversed(steps):
            path = f"{step.record_type.folder}/{step.filename}"
            try:
                folder = self._open_folder(step.record_type)
            except OSError, RegisterFsError:
                continue
            try:
                if step.kind == "replaced":
                    self._replace_file(folder, step.filename, path, step.before)
                else:
                    self._create_file(folder, step.filename, path, step.before)
            except OSError, RegisterFsError:
                pass
            finally:
                os.close(folder)
        self._undo(made)

    # -- writing a new register (`brg init`) -------------------------------------------

    def existing_targets(self) -> list[str]:
        """The files and folders `brg init` would write that are already there, in a fixed order.

        Read-only, and nothing is followed: a symlink or a dangling symlink counts, and so does a
        `.github` or `.github/workflows` that is not a real folder. Both folders may exist; what
        they hold may not clash.
        """
        found = [name for name in CONFIG_FILES if self._exists(name)]
        found += [
            record_type.folder for record_type in RecordType if self._exists(record_type.folder)
        ]
        for path in SCAFFOLD_FILES:
            blocked = self._probe(path)
            if blocked is not None and blocked not in found:
                found.append(blocked)
        return found

    def require_free_targets(self) -> None:
        """Raise `RegisterExistsError` naming every target that is already there (R6)."""
        taken = self.existing_targets()
        if taken:
            raise RegisterExistsError(", ".join(taken), "already exists; brg init changed nothing")

    def _probe(self, path: str) -> str | None:
        """The part of `path` that blocks a create (the file itself, or a parent that is a symlink
        or not a folder), or None if the path is free."""
        parts = path.split("/")
        fd = os.dup(self._root)
        try:
            for index, part in enumerate(parts):
                try:
                    info = os.stat(part, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    return None
                except OSError:
                    return "/".join(parts[: index + 1])
                if index == len(parts) - 1 or not stat.S_ISDIR(info.st_mode):
                    return "/".join(parts[: index + 1])
                try:
                    child = os.open(part, _DIR_FLAGS, dir_fd=fd)
                except OSError:
                    return "/".join(parts[: index + 1])
                os.close(fd)
                fd = child
            return None  # pragma: no cover - the loop returns on the last part
        finally:
            os.close(fd)

    def create_config(self, name: str, data: Emitted) -> None:
        """Create one config file at the root, failing if there is anything by that name."""
        content = _require_emitted(data).content
        if name not in CONFIG_FILES:
            raise InputError("that isn't a config file name")
        _check_size(name, content)
        self._create_file(self._root, name, name, content)
        _sync(self._root)

    def create_scaffold_file(self, name: str, data: Rendered) -> None:
        """Create one of the text files `brg init` writes, and the `.github` folders it needs,
        failing if there is anything by that name. A folder made for a failed file is removed."""
        content = _require_rendered(data).content
        if name not in SCAFFOLD_FILES:
            raise InputError("that isn't one of the files brg init writes")
        _check_size(name, content)
        journal: Journal = []
        try:
            self._create_scaffold(name, content, journal)
        except BaseException:
            self._undo(journal)
            raise

    def create_new_register(
        self, configs: Sequence[tuple[str, Emitted]], texts: Sequence[tuple[str, Rendered]]
    ) -> None:
        """Write a new register: the config files, then the five record folders (empty), then the
        text files. Everything is checked in memory first, then the targets are checked again, then
        each one is created in that order with no overwrite.

        If anything fails, including Ctrl-C, what this run created is removed, newest first. A file
        or folder that appears after the second check raises `InitChangedError`. A kill can leave
        some files behind; the next run refuses them (R6) and names them.
        """
        config_bytes = [(name, _require_emitted(data).content) for name, data in configs]
        text_bytes = [(name, _require_rendered(data).content) for name, data in texts]
        if any(name not in CONFIG_FILES for name, _ in config_bytes) or any(
            name not in SCAFFOLD_FILES for name, _ in text_bytes
        ):
            raise InputError("brg init writes only its own files")
        for name, content in (*config_bytes, *text_bytes):
            _check_size(name, content)
        self.require_free_targets()
        journal: Journal = []
        try:
            for name, content in config_bytes:
                self._create_file(self._root, name, name, content, journal)
            for record_type in RecordType:
                self._make_folder(self._root, record_type.folder, record_type.folder, journal)
            for name, content in text_bytes:
                self._create_scaffold(name, content, journal)
            _sync(self._root)
        except KeyboardInterrupt:
            self._undo(journal)
            raise PromptCancelledError("cancelled; nothing was written") from None
        except RegisterExistsError as error:
            self._undo(journal)
            raise InitChangedError(
                error.path, "appeared while brg init was writing; what it created was removed"
            ) from None
        except BaseException:
            self._undo(journal)
            raise

    def _create_scaffold(self, name: str, content: bytes, journal: Journal) -> None:
        folders, _, filename = name.rpartition("/")
        parent = os.dup(self._root)
        walked = ""
        try:
            for part in folders.split("/"):
                walked = f"{walked}/{part}" if walked else part
                child = self._make_folder(parent, part, walked, journal, keep_open=True)
                os.close(parent)
                parent = child
            self._create_file(parent, filename, name, content, journal)
        finally:
            os.close(parent)

    @staticmethod
    def _make_folder(
        parent: int, name: str, path: str, journal: Journal, *, keep_open: bool = False
    ) -> int:
        """Make a folder if it is not there. With `keep_open`, a folder that already exists is
        reused (it must be a real folder: a symlink is refused) and its descriptor is returned.
        Otherwise it must be new."""
        try:
            os.mkdir(name, _FOLDER_MODE, dir_fd=parent)
        except FileExistsError:
            if not keep_open:
                raise RegisterExistsError(path, "already exists") from None
        except OSError:
            raise RegisterFsError(path, "can't be created") from None
        else:
            journal.append((path, True))
            _sync(parent)
        if not keep_open:
            return -1
        try:
            return os.open(name, _DIR_FLAGS, dir_fd=parent)
        except OSError:
            raise RegisterFsError(
                path, "is a symlink or not a folder, and brg doesn't follow symlinks", UNSAFE_FILE
            ) from None

    @staticmethod
    def _create_file(
        folder: int, name: str, path: str, content: bytes, journal: Journal | None = None
    ) -> None:
        """Create a file that must not exist: O_EXCL, no symlink followed (a dangling one counts
        as existing). A write that fails removes the file."""
        try:
            fd = os.open(name, _CREATE_FLAGS, _FILE_MODE, dir_fd=folder)
        except FileExistsError:
            raise RegisterExistsError(path, "already exists") from None
        except OSError:
            raise RegisterFsError(path, "can't be created") from None
        if journal is not None:
            journal.append((path, False))
        try:
            _write_all(fd, content)
            _sync(fd)
        except OSError:
            _unlink_quietly(folder, name)
            if journal is not None:
                journal.pop()
            raise RegisterFsError(path, "couldn't be written") from None
        finally:
            os.close(fd)
        _sync(folder)

    def _undo(self, journal: Journal) -> None:
        """Remove what this run created, newest first. Best effort: a failure here is ignored so
        the error that started it is the one the caller sees."""
        for path, is_folder in reversed(journal):
            parent_path, _, name = path.rpartition("/")
            parent = os.dup(self._root)
            try:
                for part in parent_path.split("/") if parent_path else ():
                    child = os.open(part, _DIR_FLAGS, dir_fd=parent)
                    os.close(parent)
                    parent = child
                if is_folder:
                    os.rmdir(name, dir_fd=parent)
                else:
                    os.unlink(name, dir_fd=parent)
            except OSError:
                pass
            finally:
                os.close(parent)


def open_register(root: Path) -> RegisterFs:
    """Open a register for other modules.

    `RegisterFs.open` is the real work. This wrapper exists because
    tests/test_architecture.py flags any call named `open` outside this file.
    """
    return RegisterFs.open(root)
