"""`brg evidence hash`: print the SHA-256 of an evidence file (R69).

The file is named on the command line and is not a register file, so it is read here and not in
registerfs.py, which never follows a symlink. tests/test_architecture.py allows the `open` call in
`sha256_hex` and nowhere else in this module. The file is read in chunks and nothing is stored.
"""

import hashlib
import logging
import os
import stat
from pathlib import Path

import typer

from bearing_register.errors import EvidenceFileError

log = logging.getLogger(__name__)

CHUNK = 64 * 1024
# O_NONBLOCK so opening a FIFO that was swapped in can't wait for a writer; O_NOCTTY so a
# terminal device never becomes this process's controlling terminal. No O_NOFOLLOW: a symlink
# the user names is followed, because naming it is their act.
_OPEN_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY


def sha256_hex(path: Path) -> str:
    """The lowercase hex SHA-256 of the regular file at `path`.

    The path is checked with `os.stat` (which follows a symlink) before anything is opened, because
    opening some devices has side effects (a tape drive rewinds, a serial port asserts its lines).
    After the open, the descriptor must name the same file, or the path was swapped in between.
    Raises `EvidenceFileError` with a fixed message.
    """
    try:
        named = os.stat(path)
    except FileNotFoundError:
        raise EvidenceFileError("that file doesn't exist") from None
    except OSError:
        raise EvidenceFileError("that path can't be read") from None
    if not stat.S_ISREG(named.st_mode):
        raise EvidenceFileError("that path isn't a regular file")
    try:
        descriptor = os.open(path, _OPEN_FLAGS)
    except OSError:
        raise EvidenceFileError("that file can't be opened") from None
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (
            named.st_dev,
            named.st_ino,
        ):
            raise EvidenceFileError("that file changed while it was being opened")
        digest = hashlib.sha256()
        while chunk := os.read(descriptor, CHUNK):
            digest.update(chunk)
    except OSError:
        raise EvidenceFileError("that file can't be read") from None
    finally:
        os.close(descriptor)
    return digest.hexdigest()


def run(path: Path) -> int:
    """Print the file's SHA-256 and nothing else. Raises `EvidenceFileError` for a refused file."""
    typer.echo(sha256_hex(path))
    log.debug("evidence_hashed", extra={"command": "evidence hash", "exit_code": 0})
    return 0
