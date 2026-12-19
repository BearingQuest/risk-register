"""Read the git object database: the only module in `src/` that starts a process.

Every call goes through `_git`: a fixed argument list, no shell, a timeout and `-c
core.fsmonitor=false`, so a repository's own config can't start a program. Only read-only
object-database commands run (`ALLOWED`): nothing that fetches, checks out, or writes the index or
a ref. The child's environment is built here, never inherited, so a variable in the caller's
environment (`GIT_DIR`, a replace-ref switch, a config file) can't change what a read says.

A call that fails for any reason (git is missing, the folder is not a repository, a timeout, a
ref that is not there) returns `None`; the caller decides what a missing answer means. Output is
data: it is checked before it is used, and a ref or object name is validated before a call.
"""

import re
import shutil
import subprocess  # this module is the one process starter (tests/test_architecture.py)
from collections.abc import Sequence
from pathlib import Path

from pydantic_core import PydanticCustomError

from bearing_register.config import load_settings
from bearing_register.core.ids import RecordType
from bearing_register.schema.config import parse_branch

ALLOWED = frozenset({"rev-parse", "merge-base", "symbolic-ref", "ls-tree"})
TIMEOUT_SECONDS = 10
FSMONITOR_OFF = ("-c", "core.fsmonitor=false")
HEAD = "HEAD"
REMOTE_HEAD = "refs/remotes/origin/HEAD"
_REF_PREFIXES = ("refs/heads/", "refs/remotes/")
_OBJECT_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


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


def _git(args: Sequence[str], cwd: Path) -> bytes | None:
    """Run one git command in `cwd` and return its output, or None if it did not succeed."""
    if args[0] not in ALLOWED:
        raise ValueError(f"git {args[0]} is not one of the read-only commands this module runs")
    search_path = load_settings().path
    executable = shutil.which("git", path=search_path)
    if executable is None:
        return None
    try:
        done = subprocess.run(  # noqa: S603  # fixed argument list, no shell, validated names
            [executable, *FSMONITOR_OFF, *args],
            cwd=cwd,
            env=_environment(search_path),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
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


def has_commits(root: Path) -> bool:
    """Whether HEAD names a commit; a fresh `git init` has none."""
    return _git(["rev-parse", "--verify", "--quiet", "HEAD^{commit}"], root) is not None


def on_a_branch(root: Path) -> bool:
    """Whether HEAD is a branch (an unborn one, when there are no commits), not detached."""
    return _git(["symbolic-ref", "--quiet", HEAD], root) is not None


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
    if _OBJECT_ID.fullmatch(commit) is None:
        return None
    return _object_id(_git(["merge-base", commit, HEAD], root))


def record_files(root: Path, commit: str) -> bytes | None:
    """`git ls-tree -r -z` of the five record folders at `commit`, paths relative to `root`."""
    if _OBJECT_ID.fullmatch(commit) is None:
        return None
    folders = [record_type.folder for record_type in RecordType]
    return _git(["ls-tree", "-r", "-z", commit, "--", *folders], root)


def _object_id(output: bytes | None) -> str | None:
    if output is None:
        return None
    text = output.decode("ascii", "replace").strip()
    return text if _OBJECT_ID.fullmatch(text) else None
