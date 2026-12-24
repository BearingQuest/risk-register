"""The register templates (`tests/_templates.py`): a copy is the register built the long way, a test
never sees another test's changes, and a changed template is noticed."""

import types
from collections.abc import Callable
from pathlib import Path

import _edit_setup
import _new_setup
import _renumber_setup
import _templates
import pytest
from _edit_setup import build_risk_at, risk_at
from _git import git, init_repo
from _new_setup import build_root, files, make_root
from _renumber_setup import build_collision, collision
from _templates import Templates, digest

Make = Callable[[Path], Path]

CASES = [
    pytest.param(build_root, make_root, id="root"),
    pytest.param(lambda p: build_risk_at(p, "identified"), lambda p: risk_at(p), id="identified"),
    pytest.param(
        lambda p: build_risk_at(p, "assessing"), lambda p: risk_at(p, "assessing"), id="assessing"
    ),
    pytest.param(lambda p: build_risk_at(p, "active"), lambda p: risk_at(p, "active"), id="active"),
    pytest.param(build_collision, collision, id="collision"),
]


def facts(folder: Path) -> dict[str, object]:
    return {
        "files": files(folder),
        "branch": git(folder, "branch", "--show-current"),
        "log": git(folder, "log", "--all", "--format=%H %P %s"),
        "refs": git(folder, "for-each-ref", "--format=%(refname) %(objectname)"),
        "tree": git(folder, "ls-tree", "-r", "HEAD"),
        "status": git(folder, "status", "--porcelain"),
        "remotes": git(folder, "remote"),
        "config": git(folder, "config", "--local", "--list"),
        "head": (folder / ".git/HEAD").read_text(encoding="utf-8"),
    }


@pytest.mark.parametrize(("build", "copy"), CASES)
def test_a_copy_is_the_register_built_the_long_way(tmp_path: Path, build: Make, copy: Make) -> None:
    assert _templates._active is not None  # these are copies, not a second long build
    long_way, copied = build(tmp_path / "long"), copy(tmp_path / "copied")
    assert copied == tmp_path / "copied" / "reg"
    assert facts(copied) == facts(long_way)
    assert facts(copied)["status"] == ""  # the copied index is not taken for a change
    assert facts(copied)["remotes"] == ""
    for path in (copied / ".git").rglob("*"):  # nothing in the repository names the template
        assert not path.is_file() or b"brg-templates-" not in path.read_bytes()


def test_a_test_never_sees_another_tests_changes(tmp_path: Path) -> None:
    pristine = make_root(tmp_path / "pristine")
    first = make_root(tmp_path / "first")
    (first / "risks").mkdir()
    (first / "risks" / "stray.yaml").write_text("changed", encoding="utf-8")
    (first / "bearing.yaml").write_text("changed", encoding="utf-8")
    git(first, "add", "--all")
    git(first, "commit", "--quiet", "-m", "changed")
    git(first, "checkout", "--quiet", "main")
    git(first, "commit", "--quiet", "--allow-empty", "-m", "main moved")
    assert digest(first) != digest(pristine)
    second = make_root(tmp_path / "second")
    assert digest(second) == digest(pristine)
    assert facts(second) == facts(make_root(tmp_path / "third"))
    inodes = {p.lstat().st_ino for p in first.rglob("*")}
    assert inodes.isdisjoint(p.lstat().st_ino for p in second.rglob("*"))  # no shared file
    assert all(p.lstat().st_nlink == 1 for p in second.rglob("*") if p.is_file())  # no hard link


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda root: (root / "stray").write_text("x"), id="a file added"),
        pytest.param(lambda root: (root / "bearing.yaml").write_text("x"), id="a file changed"),
        pytest.param(lambda root: (root / "bearing.yaml").chmod(0o755), id="a mode changed"),
        pytest.param(lambda root: (root / ".git/HEAD").write_text("ref: x\n"), id="a ref moved"),
    ],
)
def test_a_changed_template_is_noticed(tmp_path: Path, change: Callable[[Path], object]) -> None:
    store = tmp_path / "store"
    store.mkdir()
    templates = Templates(store, {"root": build_root})
    templates.copy_of("root", tmp_path / "one")
    assert templates.untouched() == []
    change(next((store / "root").iterdir()))  # the one way in a test has not got
    assert templates.untouched() == ["root"]


def test_a_template_is_built_once_however_many_copies(tmp_path: Path) -> None:
    calls: list[Path] = []

    def build(holder: Path) -> Path:
        calls.append(holder)
        return build_root(holder)

    store = tmp_path / "store"
    store.mkdir()
    templates = Templates(store, {"root": build})
    for number in range(3):
        templates.copy_of("root", tmp_path / str(number))
    assert len(calls) == 1
    assert templates.built == ["root"]


def test_with_no_store_the_register_is_built_the_long_way(tmp_path: Path) -> None:
    previous = _templates.install(None)
    try:
        folder = make_root(tmp_path)
    finally:
        _templates.install(previous)
    assert facts(folder) == facts(build_root(tmp_path / "again"))


def test_a_run_builds_only_what_the_selected_modules_copy() -> None:
    assert _templates.needed_by([_new_setup]) == {"root"}
    assert _templates.needed_by([_edit_setup]) == {
        "risk-identified",
        "risk-assessing",
        "risk-active",
    }
    assert _templates.needed_by([_renumber_setup]) == {"collision"}
    assert _templates.needed_by([types.ModuleType("nothing")]) == set()


def test_the_fixture_git_helper_turns_automatic_maintenance_off(tmp_path: Path) -> None:
    """A detached `maintenance run --auto` after a commit would race with a walk of `.git`."""
    repo = init_repo(tmp_path / "repo")
    assert git(repo, "config", "--get", "maintenance.auto") == "false"
