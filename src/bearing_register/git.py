"""Read the git object database: the only module in `src/` that starts a process.

Every call goes through `_command`: a fixed argument list, no shell, a timeout and `-c
core.fsmonitor=false`, so a repository's own config can't start a program. Only read-only
object-database commands run (`ALLOWED`): nothing that fetches, checks out, or writes the index or
a ref. The child's environment is built here, never inherited, so a variable in the caller's
environment (`GIT_DIR`, a replace-ref switch, a config file) can't change what a read says.

`cat-file` reads blobs, as `--batch-check` (sizes) and `--batch` (content), and only on object IDs
that came out of `ls-tree`: they are checked against `OBJECT_ID` before a call and written to its
standard input, so no path or ref a person typed ever reaches it. A blob's size is checked before
any of it is read, and what is kept never exceeds the limit the caller gives.

A call that fails for any reason (git is missing, the folder is not a repository, a timeout, a
ref that is not there) returns `None`; the caller decides what a missing answer means. Output is
data: it is checked before it is used, and a ref or object name is validated before a call.
"""

import shutil
import subprocess  # this module is the one process starter (tests/test_architecture.py)
import threading
from collections.abc import Mapping, Sequence, Set
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from pydantic_core import PydanticCustomError

from bearing_register.config import load_settings
from bearing_register.core.baseline import OBJECT_ID
from bearing_register.core.ids import RecordType
from bearing_register.schema.config import parse_branch

ALLOWED = frozenset({"rev-parse", "merge-base", "symbolic-ref", "ls-tree", "cat-file"})
TIMEOUT_SECONDS = 10
FSMONITOR_OFF = ("-c", "core.fsmonitor=false")
HEAD = "HEAD"
BEARING = "bearing.yaml"
REMOTE_HEAD = "refs/remotes/origin/HEAD"
_HEADS = "refs/heads/"
_REF_PREFIXES = (_HEADS, "refs/remotes/")
_HEADER_LIMIT = 200  # the longest `<oid> blob <size>` line there can be, with room to spare
_CHUNK = 64 * 1024
_MAX_SIZE_DIGITS = 15


def _environment(search_path: str) -> dict[str, str]:
    """The child's whole environment. No HOME: no global config is read by default either, and the
    two config variables make sure of it whatever HOME is."""
    return {
        "PATH": search_path,
        "LC_ALL": "C",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_PAGER": "cat",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }


def _command(args: Sequence[str]) -> tuple[list[str], dict[str, str]] | None:
    """The full argument list and environment for one git call, or None if git is not found."""
    if args[0] not in ALLOWED:
        raise ValueError(f"git {args[0]} is not one of the read-only commands this module runs")
    search_path = load_settings().path
    executable = shutil.which("git", path=search_path)
    if executable is None:
        return None
    return [executable, *FSMONITOR_OFF, *args], _environment(search_path)


def _git(args: Sequence[str], cwd: Path, stdin: bytes | None = None) -> bytes | None:
    """Run one git command in `cwd` and return its output, or None if it did not succeed.

    `stdin` is for `cat-file`, which reads the object names to look up from it; every other call
    has no standard input.
    """
    command = _command(args)
    if command is None:
        return None
    argv, environment = command
    streams: dict[str, Any] = (
        {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
    )
    try:
        done = subprocess.run(  # noqa: S603  # fixed argument list, no shell, validated names
            argv,
            cwd=cwd,
            env=environment,
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
            **streams,
        )
    except OSError, subprocess.SubprocessError:
        return None
    return done.stdout if done.returncode == 0 else None


def _valid_ref(ref: str) -> bool:
    """HEAD, or a full branch ref whose name passes the same rules as `default_branch`."""
    if ref == HEAD:
        return True
    for prefix in _REF_PREFIXES:
        if ref.startswith(prefix):
            try:
                parse_branch(ref[len(prefix) :])
            except PydanticCustomError:
                return False
            return True
    return False


def is_repository(root: Path) -> bool:
    """Whether `root` is inside a git repository."""
    return _git(["rev-parse", "--git-dir"], root) is not None


def is_worktree_top(root: Path) -> bool:
    """Whether `root` is the top folder of a git working tree (not a subfolder, not a bare repo)."""
    output = _git(["rev-parse", "--show-toplevel"], root)
    if output is None:
        return False
    top = output.decode("utf-8", "replace").removesuffix("\n")
    return bool(top) and Path(top).resolve() == root.resolve()


def has_commits(root: Path) -> bool:
    """Whether HEAD names a commit; a fresh `git init` has none."""
    return _git(["rev-parse", "--verify", "--quiet", "HEAD^{commit}"], root) is not None


def on_a_branch(root: Path) -> bool:
    """Whether HEAD is a branch (an unborn one, when there are no commits), not detached."""
    return _git(["symbolic-ref", "--quiet", HEAD], root) is not None


def current_branch(root: Path) -> str | None:
    """The name of the branch HEAD is on, or None when HEAD is detached, the folder is not a
    repository or the name is not one brg accepts (an unborn branch has a name)."""
    output = _git(["symbolic-ref", "--quiet", HEAD], root)
    if output is None:
        return None
    ref = output.decode("utf-8", "replace").strip()
    if not ref.startswith(_HEADS):
        return None
    try:
        return parse_branch(ref.removeprefix(_HEADS))
    except PydanticCustomError:
        return None


def remote_head(root: Path) -> str | None:
    """The full ref the remote's HEAD points to, such as refs/remotes/origin/main, or None."""
    output = _git(["symbolic-ref", "--quiet", REMOTE_HEAD], root)
    if output is None:
        return None
    ref = output.decode("utf-8", "replace").strip()
    return ref if ref.startswith("refs/remotes/") and _valid_ref(ref) else None


def commit_of(root: Path, ref: str) -> str | None:
    """The commit a branch ref points to, as a hex object ID, or None if there is none."""
    if not _valid_ref(ref):
        return None
    output = _git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], root)
    return _object_id(output)


def merge_base(root: Path, commit: str) -> str | None:
    """The best common ancestor of `commit` and HEAD, or None (a shallow clone has none)."""
    if OBJECT_ID.fullmatch(commit) is None:
        return None
    return _object_id(_git(["merge-base", commit, HEAD], root))


def record_files(root: Path, commit: str) -> bytes | None:
    """`git ls-tree -r -z` of the five record folders and `bearing.yaml` at `commit`, paths
    relative to `root`. The config file comes with the same call, so the default branch's allow-list
    costs no process of its own."""
    if OBJECT_ID.fullmatch(commit) is None:
        return None
    folders = [record_type.folder for record_type in RecordType]
    return _git(["ls-tree", "-r", "-z", commit, "--", *folders, BEARING], root)


def tracked_files(root: Path) -> bytes | None:
    """`git ls-tree -r -z --full-tree HEAD`: every file HEAD tracks, from the repository root."""
    return _git(["ls-tree", "-r", "-z", "--full-tree", HEAD], root)


@dataclass(frozen=True)
class Blobs:
    """What `read_blobs` kept, by object ID: `whole` holds complete blobs, `heads` the start of
    each blob asked for as a head. A blob that is missing, not a blob, or too large to keep whole is
    absent from `whole`."""

    whole: Mapping[str, bytes]
    heads: Mapping[str, bytes]


def read_blobs(
    root: Path, whole: Set[str], heads: Set[str], max_bytes: int, head_bytes: int
) -> Blobs | None:
    """Read blobs by object ID with two calls: `cat-file --batch-check` for the sizes, then one
    `cat-file --batch` for the content.

    A blob in `whole` is kept complete if its size is at most `max_bytes`; a larger one is never
    read (unless it is also in `heads`). A blob in `heads` is kept for its first `head_bytes` bytes
    and the rest is read and thrown away in chunks, so no more than the limit is ever held. Returns
    None if any call fails, runs too long, or says something that is not what was asked for.
    """
    wanted = sorted(whole | heads)
    if any(OBJECT_ID.fullmatch(oid) is None for oid in wanted):
        return None
    if not wanted:
        return Blobs({}, {})
    sizes = _sizes(root, wanted)
    if sizes is None:
        return None
    reads: list[tuple[str, int, int]] = []  # object ID, size, how many bytes to keep
    for oid in wanted:
        size = sizes.get(oid)
        if size is None:
            continue
        keep_whole = oid in whole and size <= max_bytes
        if not keep_whole and oid not in heads:
            continue
        keep = size if keep_whole else 0
        if oid in heads:
            keep = max(keep, min(size, head_bytes))
        reads.append((oid, size, keep))
    if not reads:
        return Blobs({}, {})
    streamed = _stream(root, reads)
    if streamed is None:
        return None
    kept_whole = {
        oid: streamed[oid] for oid, size, _ in reads if oid in whole and size <= max_bytes
    }
    kept_heads = {oid: streamed[oid][:head_bytes] for oid, _, _ in reads if oid in heads}
    return Blobs(kept_whole, kept_heads)


def _sizes(root: Path, ids: Sequence[str]) -> dict[str, int] | None:
    """The size of each blob among `ids`; missing objects and other kinds of object are left out."""
    request = "".join(f"{oid}\n" for oid in ids).encode("ascii")
    output = _git(["cat-file", "--batch-check"], root, stdin=request)
    if output is None:
        return None
    lines = output.split(b"\n")
    if lines.pop() != b"" or len(lines) != len(ids):
        return None
    sizes: dict[str, int] = {}
    for oid, line in zip(ids, lines, strict=True):
        parts = line.split(b" ")
        if parts[0] != oid.encode("ascii"):
            return None
        if len(parts) == 2 and parts[1] == b"missing":
            continue
        if len(parts) != 3 or not parts[2].isdigit() or len(parts[2]) > _MAX_SIZE_DIGITS:
            return None
        if parts[1] == b"blob":
            sizes[oid] = int(parts[2])
    return sizes


def _stream(root: Path, reads: Sequence[tuple[str, int, int]]) -> dict[str, bytes] | None:
    """One `cat-file --batch` for `reads`, each checked against the size already seen."""
    command = _command(["cat-file", "--batch"])
    if command is None:
        return None
    argv, environment = command
    request = "".join(f"{oid}\n" for oid, _, _ in reads).encode("ascii")
    try:
        process = subprocess.Popen(  # noqa: S603  # fixed argument list, no shell, validated names
            argv,
            cwd=root,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None
    if process.stdin is None or process.stdout is None:
        process.kill()
        process.wait()
        return None
    timer = threading.Timer(TIMEOUT_SECONDS, process.kill)
    writer = threading.Thread(target=_feed, args=(process.stdin, request), daemon=True)
    timer.start()
    writer.start()
    found: dict[str, bytes] | None = None
    try:
        found = _read_stream(process.stdout, reads)
        if found is not None and process.wait() != 0:
            found = None
    finally:
        timer.cancel()
        process.kill()
        process.stdout.close()
        writer.join()
        process.wait()
    return found


def _feed(pipe: IO[bytes], request: bytes) -> None:
    """Write the object IDs from a thread, so a long list can't fill both pipes at once."""
    with suppress(OSError):
        pipe.write(request)
    with suppress(OSError):
        pipe.close()


def _read_stream(
    stream: IO[bytes], reads: Sequence[tuple[str, int, int]]
) -> dict[str, bytes] | None:
    found: dict[str, bytes] = {}
    for oid, size, keep in reads:
        if stream.readline(_HEADER_LIMIT) != f"{oid} blob {size}\n".encode("ascii"):
            return None
        data = stream.read(keep)
        if len(data) != keep:
            return None
        remaining = size - keep
        while remaining:
            chunk = stream.read(min(_CHUNK, remaining))
            if not chunk:
                return None
            remaining -= len(chunk)
        if stream.read(1) != b"\n":
            return None
        found[oid] = data
    return found if stream.read(1) == b"" else None


def _object_id(output: bytes | None) -> str | None:
    if output is None:
        return None
    text = output.decode("ascii", "replace").strip()
    return text if OBJECT_ID.fullmatch(text) else None
