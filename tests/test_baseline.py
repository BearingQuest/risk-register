"""The baseline: which IDs the default branch holds, read from file names in real repositories."""

from pathlib import Path

import pytest
from _git import branch_from, commit, init_repo
from _git import git as run_git
from _records import CANARY

from bearing_register import git
from bearing_register.core.baseline import (
    ABSENT,
    UNREADABLE,
    Baseline,
    RecordFacts,
    parse_config,
    parse_files,
    parse_oids,
    parse_tree,
)
from bearing_register.core.ids import RecordId
from bearing_register.lint.baseline import BaselineOptions, default_branch_name, resolve
from bearing_register.schema.config import BearingConfig

R1 = RecordId("R", 1)
R2 = RecordId("R", 2)
R3 = RecordId("R", 3)
FIRST = {"risks/R-0001-first.yaml": "id: R-0001\n"}
SECOND = {**FIRST, "risks/R-0002-second.yaml": "id: R-0002\n"}
THIRD = {**FIRST, "risks/R-0003-third.yaml": "id: R-0003\n"}
NOTHING = BaselineOptions()


def entry(path: str, mode: str = "100644", kind: str = "blob") -> bytes:
    return f"{mode} {kind} {'a' * 40}\t{path}".encode() + b"\x00"


def bearing(branch: str) -> BearingConfig:
    return BearingConfig.model_validate({"mode": "live", "default_branch": branch})


# -- parse_tree: git output is data -----------------------------------------------------------


def test_parse_tree_maps_each_record_id_to_its_path() -> None:
    output = entry("risks/R-0001-first.yaml") + entry("issues/I-0007-broken.yaml", "100755")
    assert parse_tree(output) == {
        R1: "risks/R-0001-first.yaml",
        RecordId("I", 7): "issues/I-0007-broken.yaml",
    }


@pytest.mark.parametrize(
    "line",
    [
        entry("risks/R-0001-first.yaml", "120000"),  # a symlink
        entry("risks/R-0001-first.yaml", "160000", "commit"),  # a submodule
        entry("risks/R-0001-first.yaml", kind="tree"),
        entry("risks/sub/R-0001-first.yaml"),  # nested
        entry("R-0001-first.yaml"),  # not in a record folder
        entry("docs/R-0001-first.yaml"),  # not a record folder
        entry("risks/I-0001-first.yaml"),  # an issue ID in the risks folder
        entry("risks/R-0001.yaml"),  # no slug
        entry("risks/R-0000-first.yaml"),  # IDs start at 1
        entry("risks/r-0001-first.yaml"),
        entry("risks/R-0001-first.yml"),
        b"risks/R-0001-first.yaml\x00",  # no metadata
        b"100644 blob\tonly-two-fields\x00",
        b"\x00\x00",
        b"",
    ],
)
def test_parse_tree_ignores_what_is_not_a_record_file(line: bytes) -> None:
    assert parse_tree(line) == {}


def test_parse_tree_ignores_a_name_that_is_not_utf8() -> None:
    bad = b"100644 blob " + b"a" * 40 + b"\trisks/R-0001-\xff.yaml\x00"
    assert parse_tree(bad) == {}


def test_parse_tree_keeps_the_first_path_when_two_files_hold_one_id() -> None:
    output = entry("risks/R-0001-aaa.yaml") + entry("risks/R-0001-bbb.yaml")
    assert parse_tree(output) == {R1: "risks/R-0001-aaa.yaml"}


# -- the cases with no baseline ---------------------------------------------------------------


def test_a_folder_that_is_not_a_repository_is_skipped(tmp_path: Path) -> None:
    assert resolve(tmp_path, None, NOTHING) == Baseline("skipped", has_history=False)


def test_the_required_flag_is_carried_into_a_skipped_baseline(tmp_path: Path) -> None:
    assert resolve(tmp_path, None, BaselineOptions(require=True)).required


def test_a_repository_with_no_commits_has_an_empty_baseline_that_counts_as_compared(
    tmp_path: Path,
) -> None:
    root = init_repo(tmp_path / "fresh")
    assert resolve(root, None, NOTHING) == Baseline("compared")


def test_a_detached_head_with_no_readable_branch_is_skipped(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, FIRST)
    run_git(root, "checkout", "--quiet", "--detach")
    assert resolve(root, None, NOTHING).state == "skipped"


def test_commits_but_no_branch_named_anywhere_is_skipped(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, FIRST)
    assert resolve(root, None, NOTHING).state == "skipped"


def test_a_branch_that_does_not_exist_is_skipped(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, FIRST)
    assert resolve(root, bearing("trunk"), NOTHING).state == "skipped"
    assert resolve(root, None, BaselineOptions("trunk")).state == "skipped"


def test_unrelated_histories_have_no_merge_base(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, FIRST)
    run_git(root, "checkout", "--quiet", "--orphan", "other")
    commit(root, SECOND)
    assert resolve(root, bearing("main"), NOTHING).state == "skipped"


def test_a_shallow_checkout_that_cannot_find_the_merge_base_is_skipped(tmp_path: Path) -> None:
    origin = init_repo(tmp_path / "origin")
    first = commit(origin, FIRST)
    commit(origin, SECOND)
    branch_from(origin, "feature", first)
    commit(origin, THIRD)
    clone = tmp_path / "clone"
    url = origin.as_uri()
    run_git(tmp_path, "clone", "--quiet", "--depth", "1", "--branch", "feature", url, str(clone))
    run_git(clone, "fetch", "--quiet", "--depth", "1", "origin", "main:refs/remotes/origin/main")
    assert resolve(clone, bearing("main"), NOTHING).state == "skipped"


# -- what a baseline holds --------------------------------------------------------------------


def two_branches(tmp_path: Path) -> Path:
    """main moved on (R-0002 added) after `work` branched, so tip and merge-base differ."""
    root = init_repo(tmp_path / "repo")
    first = commit(root, FIRST)
    commit(root, SECOND)
    branch_from(root, "work", first)
    return root


def test_the_tip_and_the_merge_base_are_two_different_snapshots(tmp_path: Path) -> None:
    baseline = resolve(two_branches(tmp_path), bearing("main"), NOTHING)
    assert baseline.state == "compared"
    assert set(baseline.tip) == {R1, R2}
    assert set(baseline.base) == {R1}
    assert baseline.tip[R2] == "risks/R-0002-second.yaml"


def test_the_baseline_reads_names_only_so_a_record_is_its_id_not_its_path(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, {"risks/R-0001-old-slug.yaml": CANARY})
    baseline = resolve(root, bearing("main"), NOTHING)
    assert baseline.base == {R1: "risks/R-0001-old-slug.yaml"}


def test_a_register_in_a_subfolder_gets_paths_relative_to_it(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, {f"register/{name}": text for name, text in SECOND.items()} | {"README": "x\n"})
    baseline = resolve(root / "register", bearing("main"), NOTHING)
    assert baseline.tip == {R1: "risks/R-0001-first.yaml", R2: "risks/R-0002-second.yaml"}


# -- which branch is the default branch -------------------------------------------------------


def with_three_branches(tmp_path: Path) -> Path:
    """main (R-0001), dev (+R-0002) and rel (+R-0003), each also a remote-tracking ref; the
    remote's HEAD names dev; HEAD sits on a branch cut from main."""
    root = init_repo(tmp_path / "repo")
    main = commit(root, FIRST)
    branch_from(root, "dev", main)
    dev = commit(root, SECOND)
    branch_from(root, "rel", main)
    rel = commit(root, THIRD)
    branch_from(root, "work", main)
    for name, tip in (("main", main), ("dev", dev), ("rel", rel)):
        run_git(root, "update-ref", f"refs/remotes/origin/{name}", tip)
    run_git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/dev")
    return root


def tip_of(root: Path, config: BearingConfig | None, flag: str | None) -> set[RecordId]:
    return set(resolve(root, config, BaselineOptions(flag)).tip)


def test_the_flag_beats_the_remote_head_and_bearing_yaml(tmp_path: Path) -> None:
    root = with_three_branches(tmp_path)
    assert tip_of(root, bearing("main"), "rel") == {R1, R3}


def test_the_remote_head_beats_bearing_yaml(tmp_path: Path) -> None:
    root = with_three_branches(tmp_path)
    assert tip_of(root, bearing("rel"), None) == {R1, R2}


def test_bearing_yaml_is_the_local_fallback(tmp_path: Path) -> None:
    root = with_three_branches(tmp_path)
    run_git(root, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    assert tip_of(root, bearing("rel"), None) == {R1, R3}


def test_a_flag_naming_a_missing_branch_does_not_fall_back_to_another_source(
    tmp_path: Path,
) -> None:
    root = with_three_branches(tmp_path)
    assert resolve(root, bearing("rel"), BaselineOptions("missing")).state == "skipped"


def test_a_remote_head_pointing_nowhere_does_not_fall_back_to_bearing_yaml(
    tmp_path: Path,
) -> None:
    root = with_three_branches(tmp_path)
    run_git(root, "update-ref", "-d", "refs/remotes/origin/dev")
    assert resolve(root, bearing("rel"), NOTHING).state == "skipped"


def test_the_remote_copy_of_a_branch_comes_before_the_local_one(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    main = commit(root, FIRST)
    local = commit(root, SECOND)
    run_git(root, "update-ref", "refs/remotes/origin/main", main)
    branch_from(root, "work", main)
    assert run_git(root, "rev-parse", "refs/heads/main") == local
    assert tip_of(root, None, "main") == {R1}


def test_the_local_branch_is_used_when_there_is_no_remote_copy(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, SECOND)
    assert tip_of(root, None, "main") == {R1, R2}


def test_a_head_with_no_commit_that_is_not_a_branch_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = init_repo(tmp_path / "fresh")
    monkeypatch.setattr(git, "on_a_branch", lambda root: False)
    assert resolve(root, None, NOTHING).state == "skipped"


def name_of(root: Path, config: BearingConfig | None, flag: str | None) -> str | None:
    return default_branch_name(root, config, BaselineOptions(flag))


def test_the_default_branch_name_follows_the_same_order_as_the_tip(tmp_path: Path) -> None:
    root = with_three_branches(tmp_path)
    assert name_of(root, bearing("main"), "rel") == "rel"  # the flag
    assert name_of(root, bearing("rel"), None) == "dev"  # then the remote's HEAD
    run_git(root, "symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    assert name_of(root, bearing("rel"), None) == "rel"  # then bearing.yaml
    assert name_of(root, None, None) is None  # then nothing


def test_the_default_branch_name_does_not_ask_whether_the_branch_exists(tmp_path: Path) -> None:
    root = with_three_branches(tmp_path)
    assert name_of(root, None, "missing") == "missing"
    run_git(root, "update-ref", "-d", "refs/remotes/origin/dev")
    assert name_of(root, bearing("rel"), None) == "dev"  # a dangling remote HEAD still names one


def test_the_default_branch_name_keeps_a_slash_and_drops_any_remote_name(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    tip = commit(root, FIRST)
    run_git(root, "update-ref", "refs/remotes/upstream/release/2026.1", tip)
    run_git(
        root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/upstream/release/2026.1"
    )
    assert name_of(root, None, None) == "release/2026.1"
    assert name_of(root, None, "release/2026.2") == "release/2026.2"


def test_a_tree_git_cannot_list_is_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = two_branches(tmp_path)
    monkeypatch.setattr(git, "record_files", lambda root, commit: None)
    assert resolve(root, bearing("main"), NOTHING).state == "skipped"


def test_a_replace_ref_cannot_change_what_the_default_branch_says(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "repo")
    first = commit(root, FIRST)
    second = commit(root, SECOND)
    run_git(root, "replace", second, first)
    assert run_git(root, "ls-tree", "-r", "--name-only", second).count("\n") == 0  # replaced
    assert set(resolve(root, bearing("main"), NOTHING).tip) == {R1, R2}


# -- the object IDs and the tracked files --------------------------------------------------------


def entry_with(path: str, oid: str, mode: str = "100644") -> bytes:
    return f"{mode} blob {oid}\t{path}".encode() + b"\x00"


def test_parse_oids_maps_each_record_id_to_the_object_of_the_path_parse_tree_keeps() -> None:
    first, second = "a" * 40, "b" * 64
    output = (
        entry_with("risks/R-0001-first.yaml", first)
        + entry_with("risks/R-0001-later.yaml", "c" * 40)  # the first file for an ID wins
        + entry_with("issues/I-0007-broken.yaml", second, "100755")
    )
    assert parse_oids(output) == {R1: first, RecordId("I", 7): second}
    assert parse_tree(output)[R1] == "risks/R-0001-first.yaml"


@pytest.mark.parametrize(
    "oid", ["", "a" * 39, "a" * 41, "A" * 40, "g" * 40, "a" * 40 + "\n", "a" * 63, "a" * 65]
)
def test_an_entry_whose_object_id_is_not_full_lowercase_hex_is_ignored(oid: str) -> None:
    output = entry_with("risks/R-0001-first.yaml", oid)
    assert parse_oids(output) == {}
    assert parse_tree(output) == {}
    assert parse_files(output) == {}


def test_parse_files_keeps_every_regular_file_by_path() -> None:
    output = (
        entry_with("docs/logo.png", "a" * 40)
        + entry_with("README.md", "b" * 40, "100755")
        + entry_with("link", "c" * 40, "120000")
        + b"160000 commit "
        + b"d" * 40
        + b"\tvendor/sub\x00"
        + b"040000 tree "
        + b"e" * 40
        + b"\tdocs\x00"
        + b"100644 blob "
        + b"f" * 40
        + b"\t\xff\xfe.bin\x00"  # not UTF-8
        + b"no tab here\x00"
    )
    assert parse_files(output) == {"docs/logo.png": "a" * 40, "README.md": "b" * 40}


def test_the_facts_never_show_a_title_or_status_in_a_repr() -> None:
    assert "secret" not in repr(RecordFacts("secret title", "secret-status"))
    assert "secret" not in repr(Baseline("compared", tip_facts={R1: RecordFacts("secret", "s")}))


# -- a config file at the root of the default branch ---------------------------------------------


def test_parse_config_gives_the_object_of_a_regular_file_and_absent_when_there_is_none() -> None:
    oid = "c" * 40
    output = entry_with("risks/R-0001-first.yaml", "a" * 40) + entry_with("bearing.yaml", oid)
    assert parse_config(output, "bearing.yaml") == oid
    assert parse_config(entry_with("bearing.yaml", oid, "100755"), "bearing.yaml") == oid
    assert parse_config(entry_with("risks/R-0001-first.yaml", "a" * 40), "bearing.yaml") == ABSENT
    assert parse_config(b"", "bearing.yaml") == ABSENT
    assert parse_config(entry_with("sub/bearing.yaml", oid), "bearing.yaml") == ABSENT


@pytest.mark.parametrize(
    "output",
    [
        b"120000 blob " + b"c" * 40 + b"\tbearing.yaml\x00",  # a symlink
        b"160000 commit " + b"c" * 40 + b"\tbearing.yaml\x00",  # a submodule
        b"040000 tree " + b"c" * 40 + b"\tbearing.yaml\x00",
        entry_with("bearing.yaml/inside.yaml", "c" * 40),  # a folder with files under it
        entry_with("bearing.yaml", "C" * 40),  # not a full lowercase object ID
        entry_with("bearing.yaml", "c" * 39),
        b"100644 blob\tbearing.yaml\x00",  # too few fields
    ],
)
def test_parse_config_calls_anything_but_a_regular_file_unreadable(output: bytes) -> None:
    assert parse_config(output, "bearing.yaml") == UNREADABLE


def test_the_baseline_knows_the_tips_bearing_yaml_from_the_listing_it_already_reads(
    tmp_path: Path,
) -> None:
    root = init_repo(tmp_path / "repo")
    commit(root, {**FIRST, "bearing.yaml": "mode: live\ndefault_branch: main\n"})
    found = resolve(root, None, BaselineOptions(default_branch="main"))
    expected = run_git(root, "rev-parse", "HEAD:bearing.yaml")
    assert found.tip_bearing == expected
    bare = init_repo(tmp_path / "bare")
    commit(bare, FIRST)
    assert resolve(bare, None, BaselineOptions(default_branch="main")).tip_bearing == ABSENT
