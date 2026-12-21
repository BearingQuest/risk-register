"""Plays a program in a real pseudo-terminal: reads what it shows, types answers, reports the exit.

Standard library only, and Unix only (`pty` and `termios` do not exist on Windows). The child runs
with the pseudo-terminal as its standard input, output and error and as its controlling terminal,
so `isatty()` is true, Ctrl-C (`\\x03`) becomes SIGINT for it, and output and error arrive
interleaved, as on a real screen. Echo is switched off on the slave side: what `screen` holds is
what the program printed, never a copy of what was typed, so "this answer is never printed" can be
checked against it.

`Child.on_pipes` starts the same kind of program on plain pipes. It exists only so the matching,
timeout, exit-code and transcript logic can be tested where no pseudo-terminal can be opened (a
sandbox); a program that needs a terminal (`brg init`, `brg new`) must use `Child.in_pty`.
"""

from __future__ import annotations

import codecs
import contextlib
import errno
import os
import re
import select
import signal
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

try:
    import fcntl
    import pty
    import struct
    import termios
except ImportError:  # Windows
    pty = None  # type: ignore[assignment]

STEP_TIMEOUT = 15.0  # seconds a single expect waits; Python start-up is the slow part
EXIT_TIMEOUT = 10.0  # seconds from the last answer to the program's end
TAIL_LINES = 15
SIZE = (24, 80)  # rows, columns
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

Pattern = str | re.Pattern[str]


@dataclass(frozen=True)
class Key:
    """A key that is not text: what the transcript calls it, and the byte a terminal sends."""

    name: str
    data: str


CTRL_C = Key("Ctrl-C", "\x03")


class StepFailed(Exception):
    """A step did not happen: the text it wanted, and the last lines the screen showed."""


def can_open_pty() -> str | None:
    """None where a pseudo-terminal can be opened, otherwise the reason it can't."""
    if pty is None:
        return "no pty module on this system (Windows)"
    try:
        master, slave = pty.openpty()
    except OSError as error:
        return f"cannot open a pseudo-terminal here ({error.strerror or error})"
    os.close(master)
    os.close(slave)
    return None


class Transcript:
    """Everything the program printed, in order, with each answer sent marked where it was typed.
    A secret answer is marked by its length only: the transcript never holds it."""

    def __init__(self) -> None:
        self._parts: list[str] = []
        self._line_start = True

    def heading(self, text: str) -> None:
        self._break()
        self._parts.append(f"{text}\n")
        self._line_start = True

    def screen(self, text: str) -> None:
        if text:
            self._parts.append(text)
            self._line_start = text.endswith("\n")

    def sent(self, label: str) -> None:
        self._parts.append(f"[sent: {label}]\n")
        self._line_start = True

    def text(self) -> str:
        return "".join(self._parts)

    def _break(self) -> None:
        if not self._line_start:
            self._parts.append("\n")
            self._line_start = True


class Child:
    """A started program and the two ends of its terminal (or pipes)."""

    def __init__(
        self,
        pid: int,
        read_fd: int,
        write_fd: int,
        *,
        process: subprocess.Popen[bytes] | None = None,
        keep: tuple[IO[bytes], ...] = (),
    ) -> None:
        self.pid = pid
        self.read_fd = read_fd
        self.write_fd = write_fd
        # What the Enter key sends: a terminal turns "\r" into the line end, a pipe does not.
        self.enter = b"\r" if process is None else b"\n"
        self._process = process
        self._keep = keep  # the pipe objects, held so their descriptors stay open
        self._status: int | None = None

    @classmethod
    def in_pty(cls, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> Child:
        if pty is None:
            raise StepFailed("this system has no pseudo-terminal support")
        pid, master = pty.fork()
        if pid == 0:  # the child: no output, no Python cleanup, on any failure
            try:
                os.chdir(cwd)
                attributes = termios.tcgetattr(0)
                attributes[3] &= ~termios.ECHO
                termios.tcsetattr(0, termios.TCSANOW, attributes)
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", *SIZE, 0, 0))
                os.execve(argv[0], list(argv), dict(env))  # noqa: S606  # fixed test command
            finally:
                os._exit(127)
        return cls(pid, master, master)

    @classmethod
    def on_pipes(cls, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> Child:
        process = subprocess.Popen(  # noqa: S603  # fixed test command, never outside input
            list(argv),
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert process.stdin is not None
        assert process.stdout is not None
        return cls(
            process.pid,
            process.stdout.fileno(),
            process.stdin.fileno(),
            process=process,
            keep=(process.stdin, process.stdout),
        )

    def write(self, data: bytes) -> None:
        os.write(self.write_fd, data)

    def interrupt(self) -> None:
        """Ctrl-C: the terminal turns the byte into SIGINT; on pipes there is no terminal."""
        if self._process is None:
            self.write(CTRL_C.data.encode("ascii"))
        else:
            os.kill(self.pid, signal.SIGINT)

    def reap(self, timeout: float) -> int | None:
        """The exit code (negative: the signal that ended it), or None if it is still running."""
        if self._status is not None:
            return self._status
        until = time.monotonic() + timeout
        while True:
            status = self._poll()
            if status is not None or time.monotonic() >= until:
                self._status = status
                return status
            time.sleep(0.01)

    def kill(self) -> None:
        if self._status is None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(self.pid, signal.SIGKILL)
            self.reap(5.0)

    def close(self) -> None:
        self.kill()
        if self._process is None:
            os.close(self.read_fd)
        else:
            for stream in self._keep:
                stream.close()

    def _poll(self) -> int | None:
        if self._process is not None:
            return self._process.poll()
        try:
            done, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            return -1
        return os.waitstatus_to_exitcode(status) if done else None


def _find(pending: str, pattern: Pattern) -> int | None:
    """The end of the first match in `pending`, or None."""
    if isinstance(pattern, str):
        at = pending.find(pattern)
        return None if at < 0 else at + len(pattern)
    found = pattern.search(pending)
    return None if found is None else found.end()


def describe(pattern: Pattern) -> str:
    return repr(pattern) if isinstance(pattern, str) else f"a line matching /{pattern.pattern}/"


class Session:
    """One program, one transcript: `expect` waits for text, `send` types, `finish` ends it."""

    def __init__(self, child: Child, transcript: Transcript, deadline: float) -> None:
        self._child = child
        self._transcript = transcript
        self._deadline = deadline  # a time.monotonic() value: the whole session ends by then
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._pending = ""  # shown but not yet matched
        self._screen = ""  # everything shown
        self._carry = ""  # a "\r" at the end of a chunk, until the next one says if "\n" follows
        self._ended = False

    @property
    def screen(self) -> str:
        return self._screen

    def tail(self, lines: int = TAIL_LINES) -> str:
        shown = self._screen.splitlines()[-lines:]
        return "\n".join(f"    | {line}" for line in shown) or "    | (nothing was shown)"

    def expect(self, pattern: Pattern, timeout: float = STEP_TIMEOUT) -> None:
        until = min(time.monotonic() + timeout, self._deadline)
        while True:
            end = _find(self._pending, pattern)
            if end is not None:
                self._pending = self._pending[end:]
                return
            data = self._read(until)
            if data is None:
                raise StepFailed(
                    f"timed out after {timeout:g}s waiting for {describe(pattern)}\n"
                    f"  the screen showed:\n{self.tail()}"
                )
            if not data:
                raise StepFailed(
                    f"the program ended before showing {describe(pattern)}\n"
                    f"  the screen showed:\n{self.tail()}"
                )
            self._take(data)

    def send(self, what: str | Key, *, secret: bool = False) -> None:
        if isinstance(what, Key):
            self._transcript.sent(what.name)
            if what is CTRL_C:
                self._child.interrupt()
            else:
                self._child.write(what.data.encode("ascii"))
            return
        label = what or "Enter"
        if secret:
            label = f"a secret answer, {len(what)} characters"
        self._transcript.sent(label)
        self._child.write(what.encode("utf-8") + self._child.enter)

    def finish(self, timeout: float = EXIT_TIMEOUT) -> int:
        """Read what is left until the program closes the terminal, then its exit code."""
        until = min(time.monotonic() + timeout, self._deadline)
        while not self._ended:
            data = self._read(until)
            if data is None:
                raise StepFailed(
                    f"the program did not end within {timeout:g}s of the last step\n"
                    f"  the screen showed:\n{self.tail()}"
                )
            if not data:
                break
            self._take(data)
        code = self._child.reap(max(0.5, until - time.monotonic()))
        if code is None:
            raise StepFailed("the program closed its terminal but did not exit")
        return code

    def abort(self) -> None:
        self._child.close()

    def _read(self, until: float) -> bytes | None:
        """One chunk; b"" at the end of the program's output; None when `until` has passed."""
        if self._ended:
            return b""
        remaining = until - time.monotonic()
        if remaining <= 0:
            return None
        ready, _, _ = select.select([self._child.read_fd], [], [], remaining)
        if not ready:
            return None
        try:
            data = os.read(self._child.read_fd, 65536)
        except OSError as error:
            if error.errno != errno.EIO:  # EIO: the other side of the terminal has closed
                raise
            data = b""
        if not data:
            self._ended = True
        return data

    def _take(self, data: bytes) -> None:
        text = self._carry + self._decoder.decode(data)
        self._carry = "\r" if text.endswith("\r") else ""
        text = _ANSI.sub("", text.removesuffix("\r")).replace("\r\n", "\n").replace("\r", "")
        self._pending += text
        self._screen += text
        self._transcript.screen(text)
