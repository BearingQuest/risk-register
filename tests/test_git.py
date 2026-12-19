"""git.py, the one module that starts a process: every call, its environment and its refusals."""

import os
import subprocess
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _git import commit, init_repo
from _proc import run

from bearing_register import git
from bearing_register.lint.baseline import BaselineOptions, resolve

BANNED = ["fetch", "pull", "status", "diff", "update-index", "checkout", "commit", "config", "gc"]
EXPECTED_ENVIRONMENT = {
    "PATH",
    "LC_ALL",
    "GIT_TERMINAL_PROMPT",
    "GIT_PAGER",
    "GIT_OPTIONAL_LOCKS",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_CONFIG_NOSYSTEM",
    "GIT_CONFIG_GLOBAL",
}
FILES = {"risks/R-0001-first.yaml": "id: R-0001\n"}

Call = tuple[list[str], dict[str, Any]]


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[Call]:
    """Every subprocess.run call git.py makes, recorded and then run for real."""
    recorded: list[Call] = []
    real = subprocess.run

    def recorder(args: list[str], **kwargs: Any) -> Any:
        recorded.append((list(args), kwargs))
        return real(args, **kwargs)  # the recorded call, unchanged

    monkeypatch.setattr(
        git, "subprocess", types.SimpleNamespace(**{**vars(subprocess), "run": recorder})
    )
    return recorded


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = init_repo(tmp_path / "repo")
    commit(root, FILES)
    return root


def full_comparison(root: Path) -> None:
    """Every kind of call: repository and commit checks, a remote HEAD, the tip, the merge-base
    and both trees."""
    resolve(root, None, BaselineOptions(default_branch="main"))
    git.remote_head(root)


def test_every_call_has_the_fsmonitor_flag_and_a_read_only_subcommand(
    repo: Path, calls: list[Call]
) -> None:
    full_comparison(repo)
    assert len(calls) >= 7
    for args, _kwargs in calls:
        assert args[1:3] == ["-c", "core.fsmonitor=false"]
        assert args[3] in git.ALLOWED
        assert args[3] not in BANNED


def test_the_subcommands_git_runs_are_exactly_the_four_read_only_ones() -> None:
    assert {"rev-parse", "merge-base", "symbolic-ref", "ls-tree"} == git.ALLOWED


@pytest.mark.parametrize("subcommand", BANNED)
def test_a_banned_subcommand_is_refused_before_any_process_starts(
    subcommand: str, repo: Path, calls: list[Call]
) -> None:
    with pytest.raises(ValueError, match="read-only"):
        git._git([subcommand], repo)
    assert calls == []


def test_every_call_runs_without_a_shell_with_a_timeout_and_no_stdin(
    repo: Path, calls: list[Call]
) -> None:
    full_comparison(repo)
    for _args, kwargs in calls:
        assert not kwargs.get("shell")
        assert kwargs["timeout"] == git.TIMEOUT_SECONDS
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["cwd"] == repo
        assert kwargs["check"] is False


def test_paths_come_after_a_double_dash(repo: Path, calls: list[Call]) -> None:
    full_comparison(repo)
    listings = [args for args, _ in calls if args[3] == "ls-tree"]
    assert listings
    for args in listings:
        folders = args[args.index("--") + 1 :]
        assert folders == ["risks", "issues", "findings", "controls", "acceptances"]


def test_the_environment_is_built_not_inherited(
    repo: Path, calls: list[Call], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("GIT_NO_REPLACE_OBJECTS", "0")
    monkeypatch.setenv("GIT_OPTIONAL_LOCKS", "1")
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    full_comparison(repo)
    assert calls
    for _args, kwargs in calls:
        env = kwargs["env"]
        assert set(env) == EXPECTED_ENVIRONMENT
        assert env["LC_ALL"] == "C"
        assert env["GIT_TERMINAL_PROMPT"] == "0"
        assert env["GIT_PAGER"] == "cat"
        assert env["GIT_OPTIONAL_LOCKS"] == "0"
        assert env["GIT_NO_REPLACE_OBJECTS"] == "1"
        assert env["GIT_CONFIG_NOSYSTEM"] == "1"
        assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert git.is_repository(repo)


def test_the_path_comes_from_the_settings(
    repo: Path, calls: list[Call], monkeypatch: pytest.MonkeyPatch
) -> None:
    search = f"/nonexistent-dir{os.pathsep}{os.environ['PATH']}"
    monkeypatch.setenv("PATH", search)
    assert git.is_repository(repo)
    assert calls[0][1]["env"]["PATH"] == search


def test_the_built_environment_reads_no_global_or_system_config(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[planted]\n\tglobal = yes\n", encoding="utf-8")
    config_home = home / ".config" / "git"
    config_home.mkdir(parents=True)
    (config_home / "config").write_text("[planted]\n\txdg = yes\n", encoding="utf-8")
    built = {**git._environment(os.environ["PATH"]), "HOME": str(home)}
    listing = ["git", "config", "--list", "--show-origin"]
    arguments: dict[str, Any] = {"cwd": tmp_path, "capture_output": True, "text": True}

    seen = run(listing, env=built, **arguments).stdout
    assert "planted" not in seen

    without = {
        key: value
        for key, value in built.items()
        if key not in {"GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM"}
    }
    control = run(listing, env=without, **arguments).stdout
    assert "planted.global=yes" in control, "the planted config must be readable without the fix"


def test_a_global_config_cannot_change_a_call(
    repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    config = "[core]\n\tbare = true\n\tfsmonitor = true\n"
    (home / ".gitconfig").write_text(config, encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    assert git.is_repository(repo)
    assert git.has_commits(repo)


def test_a_ref_that_git_could_read_as_an_option_never_reaches_git(
    repo: Path, calls: list[Call]
) -> None:
    for ref in ["-x", "--all", "main", "refs/heads/-x", "refs/heads/a..b", "refs/tags/v1", "x y"]:
        assert git.commit_of(repo, ref) is None
    for commit_id in ["--all", "main", "abc", "", "0" * 39, "G" * 40]:
        assert git.merge_base(repo, commit_id) is None
        assert git.record_files(repo, commit_id) is None
    assert calls == []


def test_a_full_branch_ref_and_head_are_accepted(repo: Path) -> None:
    assert git.commit_of(repo, "refs/heads/main") is not None
    assert git.commit_of(repo, "HEAD") is not None
    assert git.commit_of(repo, "refs/heads/missing") is None


def test_a_remote_head_that_is_not_a_remote_branch_ref_is_refused(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(output: bytes | None) -> Callable[..., bytes | None]:
        return lambda args, cwd: output

    for bad in [b"refs/heads/main\n", b"refs/remotes/origin/../x\n", b"-x\n", b"", b"\xff\xfe\n"]:
        monkeypatch.setattr(git, "_git", answer(bad))
        assert git.remote_head(repo) is None
    monkeypatch.setattr(git, "_git", answer(b"refs/remotes/origin/main\n"))
    assert git.remote_head(repo) == "refs/remotes/origin/main"
    monkeypatch.setattr(git, "_git", answer(None))
    assert git.remote_head(repo) is None


def test_output_that_is_not_an_object_id_is_refused(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for bad in [b"not-a-hash\n", b"", b"abc123\n", b"\xff\n", b"A" * 40 + b"\n"]:
        monkeypatch.setattr(git, "_git", lambda args, cwd, bad=bad: bad)
        assert git.commit_of(repo, "refs/heads/main") is None
        assert git.merge_base(repo, "a" * 40) is None


def test_a_folder_that_is_not_a_repository_is_not_one(tmp_path: Path) -> None:
    assert not git.is_repository(tmp_path)
    assert not git.has_commits(tmp_path)
    assert git.remote_head(tmp_path) is None


def test_a_missing_folder_gives_no_answer_instead_of_an_error(tmp_path: Path) -> None:
    assert not git.is_repository(tmp_path / "missing")


def test_a_repository_with_no_commits_has_none_but_is_on_a_branch(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "fresh")
    assert git.is_repository(root)
    assert not git.has_commits(root)
    assert git.on_a_branch(root)


def test_a_detached_head_is_not_on_a_branch(repo: Path) -> None:
    run(["git", "checkout", "--quiet", "--detach"], cwd=repo, check=True)
    assert git.has_commits(repo)
    assert not git.on_a_branch(repo)


def test_missing_git_and_a_timeout_and_a_crash_give_no_answer(
    repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def timeout(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired("git", 1)

    def crash(*args: Any, **kwargs: Any) -> Any:
        raise OSError("no")

    for failing in (timeout, crash):
        monkeypatch.setattr(
            git, "subprocess", types.SimpleNamespace(**{**vars(subprocess), "run": failing})
        )
        assert not git.is_repository(repo)
    monkeypatch.undo()
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert not git.is_repository(repo)


def test_git_py_reads_no_environment_itself() -> None:
    source = Path(git.__file__).read_text(encoding="utf-8")
    assert "os.environ" not in source
    assert "getenv" not in source
