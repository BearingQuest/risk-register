"""brg evidence hash (R69): the SHA-256 of a file the user names, read in chunks and stored nowhere.

The path is checked with `os.stat` before anything is opened, so a device is never opened to find
out it is one; after the open the descriptor must name the same file.
"""

import errno
import hashlib
import json
import os
import re
import stat
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from _proc import run
from _records import CANARY
from typer.testing import CliRunner

from bearing_register.cli import app
from bearing_register.commands import evidence
from bearing_register.commands.evidence import CHUNK, sha256_hex
from bearing_register.errors import EvidenceFileError

runner = CliRunner()
ANSI = re.compile(r"\x1b\[[0-9;]*m")


@pytest.fixture(autouse=True)
def ci_like_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")


class SpyOs:
    """Stands in for `os` inside the command module: records the reads and opens, and can run a
    hook just before the real open (to swap the file between the check and the open)."""

    def __init__(self) -> None:
        self.reads: list[int] = []
        self.opens: list[str] = []
        self.flags: list[int] = []
        self.closed: list[int] = []
        self.before_open: Callable[[Path], None] | None = None

    def __getattr__(self, name: str) -> object:
        return getattr(os, name)

    def read(self, descriptor: int, size: int) -> bytes:
        self.reads.append(size)
        return os.read(descriptor, size)

    def open(self, path: Path, flags: int) -> int:
        self.opens.append(str(path))
        self.flags.append(flags)
        if self.before_open is not None:
            self.before_open(path)
        return os.open(path, flags)

    def close(self, descriptor: int) -> None:
        self.closed.append(descriptor)
        os.close(descriptor)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> SpyOs:
    spy = SpyOs()
    monkeypatch.setattr(evidence, "os", spy)
    return spy


def message(path: Path) -> str:
    with pytest.raises(EvidenceFileError) as caught:
        sha256_hex(path)
    return str(caught.value)


# -- the digest ------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [0, 1, 100, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK + 1])
def test_the_digest_matches_hashlib(size: int, tmp_path: Path) -> None:
    content = bytes(index % 251 for index in range(size))
    path = tmp_path / "evidence.bin"
    path.write_bytes(content)
    assert sha256_hex(path) == hashlib.sha256(content).hexdigest()


def test_the_empty_file_has_the_known_digest(tmp_path: Path) -> None:
    (tmp_path / "empty").write_bytes(b"")
    assert sha256_hex(tmp_path / "empty") == (
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


def test_the_file_is_read_in_chunks_never_all_at_once(spy: SpyOs, tmp_path: Path) -> None:
    path = tmp_path / "big.bin"
    path.write_bytes(b"x" * (3 * CHUNK + 1))
    sha256_hex(path)
    assert len(spy.reads) >= 4
    assert set(spy.reads) == {CHUNK}


def test_the_file_is_opened_read_only_without_blocking_and_closed(
    spy: SpyOs, tmp_path: Path
) -> None:
    (tmp_path / "f").write_bytes(b"abc")
    sha256_hex(tmp_path / "f")
    (mode,) = spy.flags
    assert mode & os.O_NONBLOCK
    assert mode & os.O_NOCTTY
    assert not mode & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
    assert len(spy.closed) == 1


# -- what is refused, and before any open ----------------------------------------------------


def test_a_missing_file_a_directory_and_a_dangling_link_are_refused(
    spy: SpyOs, tmp_path: Path
) -> None:
    (tmp_path / "dir").mkdir()
    (tmp_path / "dangling").symlink_to(tmp_path / "nowhere")
    assert message(tmp_path / "nowhere") == "that file doesn't exist"
    assert message(tmp_path / "dangling") == "that file doesn't exist"
    assert message(tmp_path / "dir") == "that path isn't a regular file"
    assert spy.opens == []


def test_a_fifo_is_refused_without_opening_it(spy: SpyOs, tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "fifo")
    assert message(tmp_path / "fifo") == "that path isn't a regular file"
    assert spy.opens == []


@pytest.mark.skipif(not Path("/dev/null").exists(), reason="no /dev/null on this system")
def test_a_device_is_refused_without_opening_it(spy: SpyOs) -> None:
    assert message(Path("/dev/null")) == "that path isn't a regular file"
    assert message(Path("/dev")) == "that path isn't a regular file"
    assert spy.opens == []


def test_a_socket_is_refused_without_opening_it(spy: SpyOs, tmp_path: Path) -> None:
    # The sandbox can't bind a socket, so the stat result is made up; a real one is refused alike.
    fake = os.stat_result((stat.S_IFSOCK | 0o600, 1, 1, 1, 0, 0, 0, 0, 0, 0))
    spy.stat = lambda path: fake  # type: ignore[method-assign]
    assert message(tmp_path / "s") == "that path isn't a regular file"
    assert spy.opens == []


def test_a_symlink_the_user_names_is_followed_to_a_file(tmp_path: Path) -> None:
    (tmp_path / "target").write_bytes(b"the target")
    (tmp_path / "link").symlink_to(tmp_path / "target")
    (tmp_path / "chain").symlink_to(tmp_path / "link")
    expected = hashlib.sha256(b"the target").hexdigest()
    assert sha256_hex(tmp_path / "link") == expected
    assert sha256_hex(tmp_path / "chain") == expected


def test_a_symlink_to_a_directory_or_a_loop_is_refused(spy: SpyOs, tmp_path: Path) -> None:
    (tmp_path / "dir").mkdir()
    (tmp_path / "to-dir").symlink_to(tmp_path / "dir")
    (tmp_path / "loop-a").symlink_to(tmp_path / "loop-b")
    (tmp_path / "loop-b").symlink_to(tmp_path / "loop-a")
    assert message(tmp_path / "to-dir") == "that path isn't a regular file"
    assert message(tmp_path / "loop-a") == "that path can't be read"
    assert spy.opens == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a file whatever its mode")
def test_a_file_that_cant_be_opened_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "locked"
    path.write_bytes(b"x")
    path.chmod(0)
    try:
        assert message(path) == "that file can't be opened"
    finally:
        path.chmod(0o600)


def test_a_read_error_is_a_plain_message_and_the_file_is_still_closed(
    spy: SpyOs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(descriptor: int, size: int) -> bytes:
        raise OSError(errno.EIO, "disk on fire")

    (tmp_path / "f").write_bytes(b"abc")
    monkeypatch.setattr(spy, "read", fail)
    assert message(tmp_path / "f") == "that file can't be read"
    assert len(spy.closed) == 1


# -- a path swapped between the check and the open -------------------------------------------


def test_a_file_swapped_for_another_between_the_check_and_the_open_is_refused(
    spy: SpyOs, tmp_path: Path
) -> None:
    path, other = tmp_path / "evidence", tmp_path / "other"
    path.write_bytes(b"what was checked")
    other.write_bytes(b"what was swapped in")

    def swap(named: Path) -> None:
        os.replace(other, named)

    spy.before_open = swap
    assert message(path) == "that file changed while it was being opened"
    assert spy.reads == []  # nothing was read from the swapped-in file


def test_a_file_swapped_for_a_link_to_another_is_refused_too(spy: SpyOs, tmp_path: Path) -> None:
    path, other = tmp_path / "evidence", tmp_path / "other"
    path.write_bytes(b"what was checked")
    other.write_bytes(b"what was swapped in")

    def swap(named: Path) -> None:
        named.unlink()
        named.symlink_to(other)

    spy.before_open = swap
    assert message(path) == "that file changed while it was being opened"


FIFO_SWAP = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])  # the source under test, since -I ignores PYTHONPATH
from bearing_register.commands import evidence

real_open = os.open

def swapped(path, flags):
    os.unlink(path)
    os.mkfifo(path)
    return real_open(path, flags)

os.open = swapped
try:
    evidence.sha256_hex(Path(sys.argv[1]))
except evidence.EvidenceFileError as error:
    print(error)
"""


def test_a_file_swapped_for_a_fifo_is_refused_instead_of_waiting_for_a_writer(
    tmp_path: Path,
) -> None:
    """O_NONBLOCK is what keeps this from hanging; the timeout turns a hang into a failure."""
    (tmp_path / "evidence").write_bytes(b"x")
    source = Path(evidence.__file__).resolve().parents[2]
    done = run(
        [sys.executable, "-I", "-c", FIFO_SWAP, str(tmp_path / "evidence"), str(source)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "that file changed while it was being opened"


# -- the command -----------------------------------------------------------------------------


def log_events(stderr: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in stderr.splitlines() if line.startswith("{")]


def test_the_command_prints_the_digest_and_nothing_else(tmp_path: Path) -> None:
    path = tmp_path / "evidence.pdf"
    path.write_bytes(b"abc")
    result = runner.invoke(app, ["evidence", "hash", str(path)])
    assert result.exit_code == 0
    assert result.stdout == ("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\n")
    (event,) = log_events(result.stderr)
    assert event["event"] == "evidence_hashed"
    assert event["exit_code"] == 0
    assert str(path) not in result.stderr


def test_the_command_hashes_a_multi_chunk_file(tmp_path: Path) -> None:
    content = os.urandom(2 * CHUNK + 5)
    (tmp_path / "f").write_bytes(content)
    result = runner.invoke(app, ["evidence", "hash", str(tmp_path / "f")])
    assert result.stdout == hashlib.sha256(content).hexdigest() + "\n"


@pytest.mark.parametrize("kind", ["missing", "directory", "fifo"])
def test_a_refused_path_is_exit_2_with_a_plain_message_and_no_digest(
    kind: str, tmp_path: Path
) -> None:
    path = tmp_path / f"{CANARY}-{kind}"
    if kind == "directory":
        path.mkdir()
    elif kind == "fifo":
        os.mkfifo(path)
    result = runner.invoke(app, ["evidence", "hash", str(path)])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr.startswith("brg evidence hash: that ")
    assert "Traceback" not in result.output
    # neither the path (it carries the canary) nor anything from a file is repeated
    assert CANARY not in result.output
    assert any(event["event"] == "command_failed" for event in log_events(result.stderr))


def test_a_file_whose_content_is_the_canary_never_reaches_the_output(tmp_path: Path) -> None:
    (tmp_path / "f").write_text(CANARY, encoding="utf-8")
    result = runner.invoke(app, ["evidence", "hash", str(tmp_path / "f")])
    assert CANARY not in result.output


def test_the_help_says_a_named_symlink_is_followed_and_what_the_hash_proves() -> None:
    result = runner.invoke(app, ["evidence", "hash", "--help"])
    assert result.exit_code == 0
    text = " ".join(ANSI.sub("", result.stdout).split())
    assert "A symlink you name is followed." in text
    assert "proves only that a file matches the one hashed" in text
    assert "who collected the file and where the hashed copy is kept" in text


def test_evidence_is_listed_in_the_top_level_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert "evidence" in result.stdout
