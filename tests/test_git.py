"""git.py, the one module that starts a process: every call, its environment and its refusals."""

import os
import subprocess
import sys
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _git import commit, init_repo
from _proc import run

from bearing_register import git
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.runner import lint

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
    """Every subprocess.run and subprocess.Popen call git.py makes, recorded and then run for
    real. A Popen call carries `streaming=True` among its keywords."""
    recorded: list[Call] = []
    real_run = subprocess.run
    real_popen = subprocess.Popen

    def run_recorder(args: list[str], **kwargs: Any) -> Any:
        recorded.append((list(args), kwargs))
        return real_run(args, **kwargs)  # the recorded call, unchanged

    def popen_recorder(args: list[str], **kwargs: Any) -> Any:
        recorded.append((list(args), {**kwargs, "streaming": True}))
        return real_popen(args, **kwargs)

    monkeypatch.setattr(
        git,
        "subprocess",
        types.SimpleNamespace(**{**vars(subprocess), "run": run_recorder, "Popen": popen_recorder}),
    )
    return recorded


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = init_repo(tmp_path / "repo")
    commit(root, FILES)
    return root


def full_comparison(root: Path) -> None:
    """Every kind of call: repository and commit checks, a remote HEAD, the tip, the merge-base,
    both trees, HEAD's files and the blobs."""
    lint(root, BaselineOptions(default_branch="main"))
    git.remote_head(root)
    git.is_worktree_top(root)


def test_every_call_has_the_fsmonitor_flag_and_a_read_only_subcommand(
    repo: Path, calls: list[Call]
) -> None:
    full_comparison(repo)
    assert len(calls) >= 10
    for args, _kwargs in calls:
        assert args[1:3] == ["-c", "core.fsmonitor=false"]
        assert args[3] in git.ALLOWED
        assert args[3] not in BANNED


def test_the_subcommands_git_runs_are_exactly_the_five_read_only_ones() -> None:
    assert {"rev-parse", "merge-base", "symbolic-ref", "ls-tree", "cat-file"} == git.ALLOWED


@pytest.mark.parametrize("subcommand", BANNED)
def test_a_banned_subcommand_is_refused_before_any_process_starts(
    subcommand: str, repo: Path, calls: list[Call]
) -> None:
    with pytest.raises(ValueError, match="read-only"):
        git._git([subcommand], repo)
    assert calls == []


def test_every_call_runs_without_a_shell_with_a_timeout_and_no_stdin_but_cat_file(
    repo: Path, calls: list[Call]
) -> None:
    full_comparison(repo)
    for args, kwargs in calls:
        assert not kwargs.get("shell")
        assert kwargs["cwd"] == repo
        if kwargs.get("streaming"):
            assert args[3] == "cat-file"
            assert kwargs["stdin"] == subprocess.PIPE
            assert kwargs["stderr"] == subprocess.DEVNULL
            continue
        assert kwargs["timeout"] == git.TIMEOUT_SECONDS
        assert kwargs["check"] is False
        if args[3] == "cat-file":
            assert isinstance(kwargs["input"], bytes)
            assert "stdin" not in kwargs
        else:
            assert kwargs["stdin"] == subprocess.DEVNULL
            assert "input" not in kwargs


def test_paths_come_after_a_double_dash(repo: Path, calls: list[Call]) -> None:
    full_comparison(repo)
    listings = [args for args, _ in calls if args[3] == "ls-tree"]
    assert listings
    for args in listings:
        if "--full-tree" in args:  # HEAD's whole tree: no paths at all, so nothing to separate
            assert args[-1] == "HEAD"
            assert "--" not in args
            continue
        folders = args[args.index("--") + 1 :]
        assert folders == ["risks", "issues", "findings", "controls", "acceptances", "bearing.yaml"]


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


def test_the_top_of_a_working_tree_is_one_and_a_subfolder_or_a_plain_folder_is_not(
    tmp_path: Path, repo: Path
) -> None:
    sub = repo / "risks"
    assert git.is_worktree_top(repo)
    assert not git.is_worktree_top(sub)
    assert not git.is_worktree_top(tmp_path / "plain-not-made")
    plain = tmp_path / "plain"
    plain.mkdir()
    assert not git.is_worktree_top(plain)


def test_a_fresh_repository_with_no_commits_is_a_working_tree_top(tmp_path: Path) -> None:
    assert git.is_worktree_top(init_repo(tmp_path / "fresh"))


def test_the_inside_of_the_git_folder_is_not_a_working_tree_top(repo: Path) -> None:
    assert not git.is_worktree_top(repo / ".git")


def test_a_symlink_to_the_top_is_the_top_and_a_symlink_to_a_subfolder_is_not(
    tmp_path: Path, repo: Path
) -> None:
    (tmp_path / "to-top").symlink_to(repo)
    (tmp_path / "to-sub").symlink_to(repo / "risks")
    assert git.is_worktree_top(tmp_path / "to-top")
    assert not git.is_worktree_top(tmp_path / "to-sub")


def test_the_top_check_runs_only_rev_parse_show_toplevel(repo: Path, calls: list[Call]) -> None:
    git.is_worktree_top(repo)
    assert [args[3:] for args, _ in calls] == [["rev-parse", "--show-toplevel"]]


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


def test_the_current_branch_is_the_name_after_refs_heads(repo: Path) -> None:
    assert git.current_branch(repo) == "main"
    run(["git", "checkout", "--quiet", "-b", "feat/new-risk"], cwd=repo, check=True)
    assert git.current_branch(repo) == "feat/new-risk"


def test_an_unborn_branch_has_a_name(tmp_path: Path) -> None:
    assert git.current_branch(init_repo(tmp_path / "fresh", "feat")) == "feat"


def test_a_detached_head_a_missing_folder_and_a_plain_folder_have_no_current_branch(
    repo: Path, tmp_path: Path
) -> None:
    run(["git", "checkout", "--quiet", "--detach"], cwd=repo, check=True)
    assert git.current_branch(repo) is None
    assert git.current_branch(tmp_path / "missing") is None
    plain = tmp_path / "plain"
    plain.mkdir()
    assert git.current_branch(plain) is None


@pytest.mark.parametrize("name", ["a..b", "x.lock", "a//b", "-x", "a b"])
def test_a_branch_name_brg_would_not_accept_is_not_returned(
    repo: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setattr(git, "_git", lambda args, cwd, stdin=None: f"refs/heads/{name}\n".encode())
    assert git.current_branch(repo) is None


def test_a_ref_outside_refs_heads_is_not_a_current_branch(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(git, "_git", lambda args, cwd, stdin=None: b"refs/remotes/origin/main\n")
    assert git.current_branch(repo) is None


def test_the_current_branch_check_runs_only_symbolic_ref_on_head(
    repo: Path, calls: list[Call]
) -> None:
    git.current_branch(repo)
    assert [args[3:] for args, _ in calls] == [["symbolic-ref", "--quiet", "HEAD"]]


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


# -- reading blobs: cat-file, sizes first, bounded memory --------------------------------------

BIG = "x" * 300_000  # more than one drain chunk
BLOBS = {
    "risks/R-0001-first.yaml": "id: R-0001\n",
    "docs/big.bin": "\x00" + BIG,
    "docs/after.txt": "after the big one\n",
}


@pytest.fixture
def blob_repo(tmp_path: Path) -> Path:
    root = init_repo(tmp_path / "blobs")
    commit(root, BLOBS)
    return root


def oid_of(root: Path, path: str) -> str:
    return run(
        ["git", "rev-parse", f"HEAD:{path}"], cwd=root, capture_output=True, text=True
    ).stdout.strip()


def read(
    root: Path, whole: set[str], heads: set[str], max_bytes: int = 1000, head_bytes: int = 8
) -> Any:
    return git.read_blobs(root, whole, heads, max_bytes, head_bytes)


def cat_file_calls(calls: list[Call]) -> list[Call]:
    return [call for call in calls if call[0][3] == "cat-file"]


def test_a_blob_is_read_whole_when_it_is_within_the_limit(blob_repo: Path) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    blobs = read(blob_repo, {oid}, set())
    assert blobs.whole == {oid: b"id: R-0001\n"}
    assert blobs.heads == {}


def test_a_blob_over_the_limit_is_never_read_so_only_the_size_call_runs(
    blob_repo: Path, calls: list[Call]
) -> None:
    oid = oid_of(blob_repo, "docs/big.bin")
    blobs = read(blob_repo, {oid}, set(), max_bytes=1000)
    assert blobs.whole == {}
    assert [call[0][4] for call in cat_file_calls(calls)] == ["--batch-check"]


def test_the_size_limit_is_inclusive(blob_repo: Path) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    assert read(blob_repo, {oid}, set(), max_bytes=11).whole == {oid: b"id: R-0001\n"}
    assert read(blob_repo, {oid}, set(), max_bytes=10).whole == {}


def test_a_head_keeps_only_the_first_bytes_and_the_next_blob_is_still_read(
    blob_repo: Path,
) -> None:
    big = oid_of(blob_repo, "docs/big.bin")
    after = oid_of(blob_repo, "docs/after.txt")
    blobs = read(blob_repo, {after}, {big, after}, head_bytes=8)
    assert blobs.heads[big] == b"\x00" + b"x" * 7
    assert blobs.heads[after] == b"after th"
    assert blobs.whole == {after: b"after the big one\n"}


def test_a_blob_asked_for_whole_and_as_a_head_gives_both(blob_repo: Path) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    blobs = read(blob_repo, {oid}, {oid}, head_bytes=4)
    assert blobs.whole == {oid: b"id: R-0001\n"}
    assert blobs.heads == {oid: b"id: "}


def test_a_large_blob_is_drained_in_chunks_and_never_held(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sizes: list[int] = []

    class Spy:
        def __init__(self, stream: Any) -> None:
            self.stream = stream

        def readline(self, limit: int) -> bytes:
            sizes.append(limit)
            return self.stream.readline(limit)

        def read(self, size: int) -> bytes:
            sizes.append(size)
            return self.stream.read(size)

        def close(self) -> None:
            self.stream.close()

    real = subprocess.Popen

    def spied(args: list[str], **kwargs: Any) -> Any:
        process = real(args, **kwargs)
        process.stdout = Spy(process.stdout)
        return process

    monkeypatch.setattr(
        git, "subprocess", types.SimpleNamespace(**{**vars(subprocess), "Popen": spied})
    )
    big = oid_of(blob_repo, "docs/big.bin")
    assert read(blob_repo, set(), {big}, head_bytes=100).heads[big][:1] == b"\x00"
    assert sizes
    assert max(sizes) <= git._CHUNK
    assert sum(sizes) >= 300_001  # all of it was read through, none of it kept


def test_an_object_that_is_missing_or_not_a_blob_is_left_out(blob_repo: Path) -> None:
    good = oid_of(blob_repo, "risks/R-0001-first.yaml")
    tree = oid_of(blob_repo, "risks")
    blobs = read(blob_repo, {good, tree, "f" * 40}, {tree, "e" * 40})
    assert blobs.whole == {good: b"id: R-0001\n"}
    assert blobs.heads == {}


def test_only_full_hex_object_ids_are_accepted_and_nothing_starts_otherwise(
    blob_repo: Path, calls: list[Call]
) -> None:
    for bad in ["--all", "risks/R-0001-first.yaml", "HEAD", "abc", "A" * 40, "0" * 39, "a\nb"]:
        assert read(blob_repo, {bad}, set()) is None
        assert read(blob_repo, set(), {bad}) is None
    assert calls == []


def test_nothing_wanted_starts_no_process(blob_repo: Path, calls: list[Call]) -> None:
    blobs = read(blob_repo, set(), set())
    assert (blobs.whole, blobs.heads) == ({}, {})
    assert calls == []


def test_what_cat_file_is_given_is_object_ids_one_per_line(
    blob_repo: Path, calls: list[Call]
) -> None:
    ids = {oid_of(blob_repo, "risks/R-0001-first.yaml"), oid_of(blob_repo, "docs/after.txt")}
    read(blob_repo, ids, set())
    checks = [call for call in calls if call[0][4:] == ["--batch-check"]]
    assert len(checks) == 1
    assert checks[0][1]["input"] == "".join(f"{oid}\n" for oid in sorted(ids)).encode()
    streams = [call for call in calls if call[1].get("streaming")]
    assert len(streams) == 1 and streams[0][0][4:] == ["--batch"]


def test_tracked_files_lists_every_file_from_the_repository_root(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "top")
    commit(root, BLOBS)
    inner = root / "risks"
    listing = git.tracked_files(inner)
    assert listing is not None
    names = {entry.split(b"\t", 1)[1] for entry in listing.split(b"\x00") if entry}
    assert names == {path.encode() for path in BLOBS}
    assert git.tracked_files(tmp_path) is None  # not a repository


def stub_stream(monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    """Make `cat-file --batch` run a Python script instead, whatever git would say."""
    real = git._command

    def command(args: list[str]) -> Any:
        if list(args) == ["cat-file", "--batch"]:
            return [sys.executable, "-c", script], real(args)[1]
        return real(args)

    monkeypatch.setattr(git, "_command", command)


@pytest.mark.parametrize(
    "script",
    [
        "import sys; sys.stdout.write('wrong blob 3\\nabc\\n')",  # not the ID asked for
        "import sys; print('{oid} blob 99'); sys.stdout.write('abc\\n')",  # size not as measured
        "import sys; print('{oid} blob 11'); sys.stdout.write('id: R-0001\\n')",  # no newline after
        "import sys; print('{oid} tree 11')",  # not a blob
        "import sys; sys.stdout.write('{oid} tree 11\\nid: R-0001\\n\\n')",  # framed, not a blob
        "import sys; sys.stdout.write('{other} blob 11\\nid: R-0001\\n\\n')",  # framed, wrong ID
        "import sys; sys.stdout.write('{oid} blob 11\\nid: R-0001\\n\\nextra\\n')",  # extra output
        "import sys; sys.stdout.write('{oid} blob 11\\nid: R-0001\\n\\n'); sys.exit(3)",  # fails
        "import sys; sys.stdout.write('{oid} blob 11\\nid: R-0001')",  # cut short
        "",  # nothing at all
    ],
)
def test_a_stream_that_is_not_what_was_asked_for_is_refused(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch, script: str
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    stub_stream(monkeypatch, script.replace("{oid}", oid).replace("{other}", "e" * 40))
    assert read(blob_repo, {oid}, set()) is None


def test_the_honest_stub_passes_so_the_refusals_above_are_about_the_stream(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    stub_stream(monkeypatch, f"import sys; sys.stdout.write('{oid} blob 11\\nid: R-0001\\n\\n')")
    assert read(blob_repo, {oid}, set()).whole == {oid: b"id: R-0001\n"}


def test_a_stream_that_hangs_is_killed_at_the_deadline(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    stub_stream(monkeypatch, "import time; time.sleep(60)")
    monkeypatch.setattr(git, "TIMEOUT_SECONDS", 0.5)
    started = time.monotonic()
    assert read(blob_repo, {oid}, set()) is None
    assert time.monotonic() - started < 10


@pytest.mark.parametrize(
    "output",
    [
        b"",  # no answer for a blob that was asked about
        b"{oid} blob 11",  # no line end
        b"{oid} blob 11\n{oid} blob 11\n",  # two lines for one question
        b"other blob 11\n",  # not the ID asked about
        b"{oid} blob x\n",
        b"{oid} blob -1\n",
        b"{oid} blob " + b"9" * 40 + b"\n",
        b"{oid}\n",
        b"{oid} blob 11 extra\n",
    ],
)
def test_a_size_answer_that_is_not_one_clean_line_per_object_is_refused(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch, output: bytes
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    monkeypatch.setattr(
        git, "_git", lambda args, cwd, stdin=None: output.replace(b"{oid}", oid.encode())
    )
    assert read(blob_repo, {oid}, set()) is None


def test_git_missing_or_failing_gives_no_blobs(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert read(blob_repo, {oid}, set()) is None


def test_a_stream_cut_short_in_the_middle_of_a_large_blob_is_refused(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    big = oid_of(blob_repo, "docs/big.bin")
    script = f"import sys; sys.stdout.write('{big} blob 300001\\n' + 'x' * 100000)"
    stub_stream(monkeypatch, script)
    assert read(blob_repo, set(), {big}, head_bytes=8) is None


def test_a_process_that_cannot_start_gives_no_blobs(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise OSError("no")

    monkeypatch.setattr(
        git, "subprocess", types.SimpleNamespace(**{**vars(subprocess), "Popen": refuse})
    )
    assert read(blob_repo, {oid}, set()) is None


def test_a_process_without_its_pipes_is_stopped_and_gives_no_blobs(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    stopped: list[str] = []
    pipeless = types.SimpleNamespace(
        stdin=None, stdout=None, kill=lambda: stopped.append("kill"), wait=lambda: 0
    )
    monkeypatch.setattr(
        git,
        "subprocess",
        types.SimpleNamespace(**{**vars(subprocess), "Popen": lambda *args, **kwargs: pipeless}),
    )
    assert read(blob_repo, {oid}, set()) is None
    assert stopped == ["kill"]


def test_git_going_missing_between_the_two_calls_gives_no_blobs(
    blob_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oid = oid_of(blob_repo, "risks/R-0001-first.yaml")
    real = git._command

    def command(args: list[str]) -> Any:
        return None if list(args) == ["cat-file", "--batch"] else real(args)

    monkeypatch.setattr(git, "_command", command)
    assert read(blob_repo, {oid}, set()) is None


def test_a_usual_run_starts_ten_git_processes_and_the_default_branchs_config_adds_none(
    tmp_path: Path, calls: list[Call]
) -> None:
    options = BaselineOptions(default_branch="main")
    bare = init_repo(tmp_path / "bare")
    commit(bare, FILES)
    lint(bare, options)
    configured = init_repo(tmp_path / "configured")
    commit(configured, {**FILES, "bearing.yaml": "mode: live\n"})
    first = len(calls)
    lint(configured, options)
    assert first == 10
    assert len(calls) - first == 10
    assert [args[4] for args, _ in calls[-10:] if args[3] == "cat-file"] == [
        "--batch-check",
        "--batch",
    ]
