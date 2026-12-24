"""Real git repositories for the tests that need a default branch to compare with.

Every repository is built here, with a fixed author, date and default branch name and no global
or system config, so a test never depends on the developer's git setup. `src/` never commits:
only these fixtures do. Every process starts through `_proc.run`.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from _proc import run

DATE = "2026-12-01T12:00:00+0000"
IDENTITY = {
    "GIT_AUTHOR_NAME": "Test Author",
    "GIT_AUTHOR_EMAIL": "author@example.invalid",
    "GIT_AUTHOR_DATE": DATE,
    "GIT_COMMITTER_NAME": "Test Author",
    "GIT_COMMITTER_EMAIL": "author@example.invalid",
    "GIT_COMMITTER_DATE": DATE,
}


def environment() -> dict[str, str]:
    """The fixture's whole environment: PATH for git, a fixed identity and no config files."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        **IDENTITY,
    }


def git(root: Path, *args: str) -> str:
    """Run a fixture git command in `root`; a failure raises.

    `maintenance.auto=false`: after a commit git can start `maintenance run --auto` detached, and
    its `objects/maintenance.lock` comes and goes while a test walks `.git`.
    """
    done = run(
        ["git", "-c", "commit.gpgsign=false", "-c", "maintenance.auto=false", *args],
        cwd=root,
        env=environment(),
        capture_output=True,
        text=True,
        check=True,
    )
    return str(done.stdout).strip()


def init_repo(root: Path, branch: str = "main") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "--quiet", "-b", branch)
    return root


def commit(root: Path, files: Mapping[str, str], message: str = "commit") -> str:
    """Make the working tree exactly `files`, commit it, and return the commit's ID."""
    clear(root)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "--allow-empty", "-m", message)
    return git(root, "rev-parse", "HEAD")


def clear(root: Path) -> None:
    """Empty the working tree (everything but .git)."""
    for path in root.iterdir():
        if path.name != ".git":
            _remove(path)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        for child in path.iterdir():
            _remove(child)
        path.rmdir()
    else:
        path.unlink()


def branch_from(root: Path, name: str, commit_id: str) -> None:
    """Start branch `name` at `commit_id` and check it out."""
    git(root, "checkout", "--quiet", "-b", name, commit_id)


def repo_with_history(
    root: Path, main: tuple[Mapping[str, str], ...], branch_after: int | None, trunk: str = "main"
) -> Path:
    """The trunk with `main`'s trees committed in order; then HEAD on a branch `work` that starts
    after commit number `branch_after` (None keeps HEAD on the trunk)."""
    init_repo(root, trunk)
    commits = [commit(root, files, f"commit {number}") for number, files in enumerate(main)]
    if branch_after is not None:
        branch_from(root, "work", commits[branch_after])
    return root


def with_default_branch(root: Path) -> Path:
    """An empty repository with one empty commit on `main` and a remote HEAD naming it, so a plain
    `brg lint --root` of a folder inside it can read the default branch and nothing is skipped."""
    init_repo(root)
    tip = commit(root, {}, "empty")
    git(root, "update-ref", "refs/remotes/origin/main", tip)
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return root
