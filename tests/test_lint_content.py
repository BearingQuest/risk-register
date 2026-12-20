"""W120, E202 and E109 end to end, in real repositories: what a record's title and status say on
the default branch, and which files HEAD tracks are binary."""

import json
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path

import pytest
from _git import clear, commit, init_repo, repo_with_history
from _git import git as run_git
from _golden import write_register
from _records import fixture_text
from typer.testing import CliRunner

from bearing_register import git
from bearing_register.cli import app
from bearing_register.core.ids import RecordType
from bearing_register.core.titles import similarity
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.examples import RISK
from bearing_register.lint.report import Finding, render
from bearing_register.lint.runner import exit_status, lint

runner = CliRunner()
MAIN = "mode: live\ndefault_branch: main\n"
OPTIONS = BaselineOptions()
STOLEN = "Attacker signs in with a stolen password"
STOLEN_PLURAL = "Attacker signs in with stolen passwords"
BACKUPS = "Backups cannot be restored after a ransomware attack"
CANARY_TITLE = "Zebracorn xylophone hazard"


@pytest.fixture(autouse=True)
def debug_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "80")


def risk(number: int, title: str = STOLEN, status: str = "identified") -> tuple[str, str]:
    """A valid risk R-000<number> and its path."""
    text = RISK.replace("R-0001", f"R-000{number}").replace(STOLEN, title)
    return f"risks/R-000{number}-risk.yaml", text.replace("status: identified", f"status: {status}")


def tree(*records: tuple[str, str], bearing: str = MAIN) -> dict[str, str]:
    return {"bearing.yaml": bearing, **dict(records)}


def branch(
    tmp_path: Path,
    main: tuple[Mapping[str, str], ...],
    working: Mapping[str, str],
    after: int | None = 0,
) -> Path:
    """The trunk's commits, HEAD on a branch cut after commit `after`, `working` on disk."""
    root = repo_with_history(tmp_path / "repo", main, after)
    clear(root)
    return write_register(root, {"bearing.yaml": MAIN, **working})


def found(root: Path, code: str, options: BaselineOptions | None = OPTIONS) -> list[Finding]:
    return [finding for finding in lint(root, options).findings if finding.code == code]


def pairs(root: Path, code: str) -> list[tuple[str | None, str | None]]:
    return [(finding.path, finding.other) for finding in found(root, code)]


# -- W120: a new record's title is close to another record's ------------------------------------


def test_a_new_record_close_to_a_working_tree_record_names_that_file(tmp_path: Path) -> None:
    old, new = risk(1), risk(2, STOLEN_PLURAL)
    root = branch(tmp_path, (tree(old),), tree(old, new))
    assert pairs(root, "BRG-W120") == [(new[0], old[0])]


def test_a_record_on_the_default_branch_that_this_branch_lacks_is_still_compared(
    tmp_path: Path,
) -> None:
    base, moved, new = risk(1, BACKUPS), risk(2), risk(3, STOLEN_PLURAL)
    root = branch(tmp_path, (tree(base), tree(base, moved)), tree(base, new))
    assert pairs(root, "BRG-W120") == [(new[0], moved[0])]


def test_the_tip_loses_to_the_working_tree_when_both_hold_an_id(tmp_path: Path) -> None:
    # R-0002 says "stolen password" on the default branch and has been retitled here, so only the
    # new title counts: it is not close to the new record.
    base, new = risk(1, BACKUPS), risk(3, STOLEN)
    before, after = risk(2, STOLEN), risk(2, "Unpatched web server")
    root = branch(tmp_path, (tree(base, before), tree(base, before)), tree(base, after, new), 1)
    assert found(root, "BRG-W120") == []


def test_two_new_records_on_one_branch_are_compared_and_each_gets_a_finding(
    tmp_path: Path,
) -> None:
    base, first, second = risk(1, BACKUPS), risk(2), risk(3, STOLEN_PLURAL)
    root = branch(tmp_path, (tree(base),), tree(base, first, second))
    assert pairs(root, "BRG-W120") == [(first[0], second[0]), (second[0], first[0])]


def test_a_record_that_is_already_on_the_default_branch_is_never_the_one_reported(
    tmp_path: Path,
) -> None:
    one, two = risk(1), risk(2, STOLEN_PLURAL)
    root = branch(tmp_path, (tree(one, two),), tree(one, two))
    assert found(root, "BRG-W120") == []


def test_the_closest_record_is_named_and_a_tie_goes_to_the_lowest_path(tmp_path: Path) -> None:
    base = risk(1, BACKUPS)
    near, nearest, same = risk(2, STOLEN_PLURAL), risk(3, STOLEN), risk(4, STOLEN)
    new = risk(5, STOLEN)
    root = branch(tmp_path, (tree(base),), tree(base, near, nearest, same, new))
    [mine] = [f for f in found(root, "BRG-W120") if f.path == new[0]]
    assert mine.other == nearest[0]  # not near (R-0002) and not same (R-0004), the later tie


def test_the_finding_names_the_title_field_and_its_line(tmp_path: Path) -> None:
    old, new = risk(1), risk(2, STOLEN_PLURAL)
    root = branch(tmp_path, (tree(old),), tree(old, new))
    [finding] = found(root, "BRG-W120")
    assert (finding.path, finding.field, finding.line) == (new[0], "title", 4)
    assert new[1].splitlines()[3].startswith("title:")


def test_every_type_with_a_title_is_compared_with_every_other(tmp_path: Path) -> None:
    issue_path = "issues/I-0001-backup.yaml"
    issue = fixture_text("minimal", RecordType.ISSUE).replace(
        "Nightly backup failed to restore in a test", STOLEN
    )
    old = risk(1)
    root = branch(tmp_path, (tree(old),), tree(old, (issue_path, issue)))
    assert pairs(root, "BRG-W120") == [(issue_path, old[0])]


def test_an_acceptance_has_no_title_and_is_neither_reported_nor_named(tmp_path: Path) -> None:
    old = risk(1)
    acceptance = ("acceptances/A-0001-x.yaml", fixture_text("minimal", RecordType.ACCEPTANCE))
    root = branch(tmp_path, (tree(old),), tree(old, acceptance))
    assert found(root, "BRG-W120") == []


def test_the_threshold_comes_from_bearing_yaml_and_defaults_to_085(tmp_path: Path) -> None:
    old, new = risk(1, "Weak backups"), risk(2, "Weak backup copies")
    ratio = similarity("Weak backups", "Weak backup copies")
    assert Fraction(1, 2) <= ratio < Fraction(85, 100)  # close enough for 0.50, not for 0.85
    for name, setting, expected in [
        ("default", "", 0),
        ("explicit", "title_similarity: 0.85\n", 0),
        ("loose", "title_similarity: 0.50\n", 1),
    ]:
        bearing = MAIN + setting
        working = tree(old, new, bearing=bearing)
        root = branch(tmp_path / name, (tree(old, bearing=bearing),), working)
        assert len(found(root, "BRG-W120")) == expected, name


def test_a_ratio_of_exactly_the_threshold_is_a_finding(tmp_path: Path) -> None:
    # 20 characters each with 3 substituted: 34/40 = 0.85 exactly. A float of the ratio is a hair
    # under 0.85 once turned into a Decimal, which would let this pair through.
    old, new = risk(1, "abcdefghijklmnopqrst"), risk(2, "abcXefghijXlmnopqXst")
    assert similarity("abcdefghijklmnopqrst", "abcXefghijXlmnopqXst") == Fraction(85, 100)
    root = branch(tmp_path, (tree(old),), tree(old, new))
    assert pairs(root, "BRG-W120") == [(new[0], old[0])]


def test_a_threshold_of_one_needs_titles_that_are_equal_once_normalised(tmp_path: Path) -> None:
    bearing = MAIN + "title_similarity: 1.00\n"
    old = risk(1, "Stolen   PASSWORD sign-in")
    near, same = risk(2, "Stolen password sign-ins"), risk(3, "stolen password SIGN-IN")
    root = branch(tmp_path, (tree(old, bearing=bearing),), tree(old, near, same, bearing=bearing))
    assert pairs(root, "BRG-W120") == [(same[0], old[0])]


def test_a_tip_record_that_loads_only_with_an_adopter_category_is_still_compared(
    tmp_path: Path,
) -> None:
    bearing = (
        MAIN
        + "categories:\n  add:\n    - id: physical-security\n      name: Physical\n"
        + "      covers: buildings\n"
    )
    base = risk(1, BACKUPS)
    tip_path, tip_text = risk(2, STOLEN, "assessing")
    tip = (tip_path, tip_text + "category: physical-security\n")
    new = risk(3, STOLEN_PLURAL)
    root = branch(
        tmp_path,
        (tree(base, bearing=bearing), tree(base, tip, bearing=bearing)),
        tree(base, new, bearing=bearing),
    )
    assert pairs(root, "BRG-W120") == [(new[0], tip[0])]


def test_a_blob_on_the_default_branch_that_does_not_load_is_skipped_without_a_word(
    tmp_path: Path,
) -> None:
    base, new = risk(1, BACKUPS), risk(3, STOLEN_PLURAL)
    broken = ("risks/R-0002-broken.yaml", "id: [\n")
    root = branch(tmp_path, (tree(base), tree(base, broken)), tree(base, new))
    assert [(f.code, f.path) for f in lint(root, OPTIONS).findings] == []


def test_nothing_is_compared_without_a_baseline_or_when_it_was_skipped(tmp_path: Path) -> None:
    one, two = risk(1), risk(2, STOLEN_PLURAL)
    write_register(tmp_path, tree(one, two))
    assert lint(tmp_path).findings == ()  # no options: nothing is compared
    assert [f.code for f in lint(tmp_path, OPTIONS).findings] == ["BRG-W301"]  # not a repository


def test_a_repository_with_no_commits_treats_every_record_as_new(tmp_path: Path) -> None:
    one, two = risk(1), risk(2, STOLEN_PLURAL)
    root = init_repo(tmp_path / "fresh")
    write_register(root, tree(one, two))
    assert pairs(root, "BRG-W120") == [(one[0], two[0]), (two[0], one[0])]


def test_the_finding_is_a_warning_that_names_the_other_file_and_never_a_title(
    tmp_path: Path,
) -> None:
    old, new = risk(1, CANARY_TITLE), risk(2, CANARY_TITLE + "s")
    root = branch(tmp_path, (tree(old),), tree(old, new))
    result = lint(root, OPTIONS)
    out = render(result)
    assert exit_status(result) == 0
    sentence = f"This new record's title is close to the title of the record in {old[0]}."
    assert f"warning BRG-W120 {new[0]}:4: {sentence}" in out
    assert "Zebracorn" not in out


# -- E202: the status moved in a way the lifecycle does not allow --------------------------------

MOVES = [
    ("identified", "assessing", True),
    ("assessing", "active", True),
    ("active", "accepted", True),
    ("active", "monitored", True),
    ("accepted", "active", True),
    ("monitored", "active", True),
    ("assessing", "closed", True),
    ("identified", "superseded", True),
    ("identified", "identified", True),
    ("identified", "active", False),
    ("identified", "accepted", False),
    ("assessing", "accepted", False),
    ("active", "assessing", False),
    ("accepted", "monitored", False),
    ("monitored", "accepted", False),
    ("closed", "active", False),
    ("closed", "superseded", False),
    ("superseded", "closed", False),
]


@pytest.mark.parametrize(("before", "after", "ok"), MOVES)
def test_a_risk_status_move_is_judged_against_the_merge_base(
    tmp_path: Path, before: str, after: str, ok: bool
) -> None:
    root = branch(tmp_path, (tree(risk(1, status=before)),), tree(risk(1, status=after)))
    findings = found(root, "BRG-E202")
    if ok:
        assert findings == []
    else:
        assert [(f.path, f.field, f.line) for f in findings] == [
            ("risks/R-0001-risk.yaml", "status", 3)
        ]


def minimal(record_type: RecordType) -> tuple[str, str]:
    folder = Path(__file__).parent / "fixtures" / "records" / "minimal" / record_type.folder
    (path,) = sorted(folder.glob("*.yaml"))
    return f"{record_type.folder}/{path.name}", path.read_text(encoding="utf-8")


def with_status(record: tuple[str, str], status: str) -> tuple[str, str]:
    lines = [
        f"status: {status}" if line.startswith("status:") else line
        for line in record[1].splitlines()
    ]
    return record[0], "\n".join(lines) + "\n"


@pytest.mark.parametrize("record_type", list(RecordType))
@pytest.mark.parametrize(("before", "after"), [("closed", "superseded"), ("superseded", "closed")])
def test_a_closed_or_superseded_record_of_any_type_cannot_become_the_other(
    tmp_path: Path, record_type: RecordType, before: str, after: str
) -> None:
    record = minimal(record_type)
    root = branch(tmp_path, (tree(with_status(record, before)),), tree(with_status(record, after)))
    assert [f.path for f in found(root, "BRG-E202")] == [record[0]]


@pytest.mark.parametrize("record_type", list(RecordType))
def test_every_type_may_be_closed_from_its_first_status(
    tmp_path: Path, record_type: RecordType
) -> None:
    record = minimal(record_type)
    root = branch(tmp_path, (tree(record),), tree(with_status(record, "closed")))
    assert found(root, "BRG-E202") == []


def test_a_record_new_on_this_branch_may_start_at_any_status(tmp_path: Path) -> None:
    base = risk(1)
    root = branch(
        tmp_path,
        (tree(base),),
        tree(base, risk(2, status="accepted"), risk(3, status="closed")),
    )
    assert found(root, "BRG-E202") == []


def test_only_the_merge_base_counts_not_what_the_default_branch_did_since(
    tmp_path: Path,
) -> None:
    # The default branch moved R-0001 to closed after this branch was cut; this branch moved it to
    # assessing. Against the merge-base (identified) that is a legal step.
    root = branch(
        tmp_path,
        (tree(risk(1)), tree(risk(1, status="closed"))),
        tree(risk(1, status="assessing")),
    )
    assert found(root, "BRG-E202") == []


def test_a_file_that_did_not_load_on_either_side_is_skipped(tmp_path: Path) -> None:
    path = "risks/R-0001-risk.yaml"
    root = branch(tmp_path, (tree((path, "id: [\n")),), tree(risk(1, status="active")))
    assert found(root, "BRG-E202") == []
    root = branch(tmp_path / "two", (tree(risk(1)),), tree((path, "id: [\n")))
    assert found(root, "BRG-E202") == []


def test_a_base_blob_over_the_size_limit_is_skipped_not_read(tmp_path: Path) -> None:
    path, text = risk(1, status="closed")
    big = text + "# " + "x" * 300_000 + "\n"
    root = branch(tmp_path, (tree((path, big)),), tree(risk(1)))
    assert found(root, "BRG-E202") == []


def test_the_message_is_the_rules_sentence_with_the_file_the_line_and_no_status(
    tmp_path: Path,
) -> None:
    root = branch(tmp_path, (tree(risk(1, status="closed")),), tree(risk(1, status="active")))
    out = render(lint(root, OPTIONS))
    [line] = [text for text in out.splitlines() if "BRG-E202" in text]
    assert line.startswith("error BRG-E202 risks/R-0001-risk.yaml:3: The status moved from ")
    assert "closed" not in line
    assert "active" not in line


# -- E109: a binary file is tracked outside the allow-list ---------------------------------------


def repo_with(tmp_path: Path, files: Mapping[str, str], bearing: str = MAIN) -> Path:
    root = init_repo(tmp_path / "bin")
    commit(root, {"bearing.yaml": bearing, **files})
    return root


def binary_paths(root: Path, options: BaselineOptions | None = OPTIONS) -> list[str | None]:
    return [f.path for f in found(root, "BRG-E109", options)]


def test_a_tracked_file_with_a_nul_byte_is_an_error_at_its_path(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"docs/logo.png": "PNG\x00", "docs/notes.txt": "plain\n"})
    assert binary_paths(root) == ["docs/logo.png"]
    assert exit_status(lint(root, OPTIONS)) == 1


def test_the_window_is_the_first_8000_bytes(tmp_path: Path) -> None:
    root = repo_with(
        tmp_path,
        {"inside.bin": "a" * 7999 + "\x00", "outside.bin": "a" * 8000 + "\x00", "empty": ""},
    )
    assert binary_paths(root) == ["inside.bin"]


def test_a_binary_file_larger_than_the_record_limit_is_found_too(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"data.bin": "\x00" + "x" * 400_000})
    assert binary_paths(root) == ["data.bin"]


def test_a_pattern_in_binary_allow_lets_a_path_through_and_others_still_fail(
    tmp_path: Path,
) -> None:
    bearing = MAIN + 'binary_allow:\n  - "docs/**"\n  - "*.ico"\n'
    files = {
        "docs/a/logo.png": "\x00",
        "favicon.ico": "\x00",
        "tool.bin": "\x00",
        "x/y.ico": "\x00",
    }
    root = repo_with(tmp_path, files, bearing)
    assert sorted(p for p in binary_paths(root) if p) == ["tool.bin", "x/y.ico"]


def test_a_change_to_binary_allow_in_the_working_tree_does_not_help(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"logo.png": "\x00"})
    assert binary_paths(root) == ["logo.png"]
    (root / "bearing.yaml").write_text(MAIN + 'binary_allow:\n  - "*.png"\n', encoding="utf-8")
    assert binary_paths(root) == ["logo.png"]


# -- the allow-list is the default branch's, never the pull request's ----------------------------

WIDE = MAIN + 'binary_allow:\n  - "**"\n'
DOCS = MAIN + 'binary_allow:\n  - "docs/**"\n'
BY_FLAG = BaselineOptions(default_branch="main")


def pull_request(tmp_path: Path, main: Mapping[str, str], change: Mapping[str, str]) -> Path:
    """`main` committed on the default branch; HEAD on a branch cut there, `change` committed."""
    root = repo_with_history(tmp_path / "pr", (main,), 0)
    commit(root, {**main, **change}, "the pull request")
    return root


def test_a_pull_request_that_adds_a_binary_and_widens_binary_allow_gets_e109(
    tmp_path: Path,
) -> None:
    root = pull_request(
        tmp_path,
        {"bearing.yaml": MAIN, "README.md": "text\n"},
        {"bearing.yaml": WIDE, "logo.png": "\x00"},
    )
    assert binary_paths(root) == ["logo.png"]


def test_a_binary_listed_in_the_default_branchs_binary_allow_passes(tmp_path: Path) -> None:
    root = pull_request(
        tmp_path,
        {"bearing.yaml": DOCS, "README.md": "text\n"},
        {"docs/logo.png": "\x00", "tool.bin": "\x00"},
    )
    assert binary_paths(root) == ["tool.bin"]


def test_the_default_branchs_list_wins_when_the_pull_request_narrows_it_too(
    tmp_path: Path,
) -> None:
    root = pull_request(
        tmp_path,
        {"bearing.yaml": DOCS, "docs/logo.png": "\x00"},
        {"bearing.yaml": MAIN},  # the branch drops the list; the default branch's still counts
    )
    assert binary_paths(root) == []


def test_a_default_branch_with_no_bearing_yaml_falls_back_to_the_working_trees(
    tmp_path: Path,
) -> None:
    change = {"bearing.yaml": DOCS, "docs/logo.png": "\x00", "tool.bin": "\x00"}
    root = pull_request(tmp_path / "with", {"README.md": "text\n"}, change)
    assert binary_paths(root, BY_FLAG) == ["tool.bin"]
    bare = {**change, "bearing.yaml": MAIN}
    root = pull_request(tmp_path / "without", {"README.md": "text\n"}, bare)
    assert binary_paths(root, BY_FLAG) == ["docs/logo.png", "tool.bin"]


def break_the_tip_bearing_oversize() -> str:
    return MAIN + "# " + "x" * 300_000 + "\n"


@pytest.mark.parametrize(
    "tip_bearing",
    ["mode: [\n", MAIN + "surprise: 1\n", "mode: sometimes\n", "- not\n- a mapping\n"],
    ids=["bad yaml", "unknown field", "bad value", "not a mapping"],
)
def test_a_default_branch_bearing_yaml_that_does_not_load_skips_and_never_falls_back(
    tmp_path: Path, tip_bearing: str
) -> None:
    root = pull_request(
        tmp_path,
        {"bearing.yaml": tip_bearing, "README.md": "text\n"},
        {"bearing.yaml": WIDE, "logo.png": "\x00"},
    )
    assert [f.code for f in lint(root, BY_FLAG).findings] == ["BRG-W301"]
    required = lint(root, BaselineOptions(default_branch="main", require=True))
    assert [f.code for f in required.findings] == ["BRG-E301"]
    assert exit_status(required) == 1


def test_an_oversize_default_branch_bearing_yaml_skips_and_never_falls_back(
    tmp_path: Path,
) -> None:
    root = pull_request(
        tmp_path,
        {"bearing.yaml": break_the_tip_bearing_oversize()},
        {"bearing.yaml": WIDE, "logo.png": "\x00"},
    )
    assert [f.code for f in lint(root, BY_FLAG).findings] == ["BRG-W301"]


def test_a_default_branch_bearing_yaml_that_is_a_symlink_skips(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "link")
    (root / "real.yaml").write_text(MAIN, encoding="utf-8")
    (root / "bearing.yaml").symlink_to("real.yaml")
    run_git(root, "add", "--all")
    run_git(root, "commit", "--quiet", "-m", "the default branch")
    run_git(root, "checkout", "--quiet", "-b", "work")
    commit(root, {"bearing.yaml": WIDE, "logo.png": "\x00"}, "the pull request")
    assert [f.code for f in lint(root, BY_FLAG).findings] == ["BRG-W301"]


def test_a_skipped_baseline_runs_no_binary_check_and_reads_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("git was read for a skipped baseline")

    monkeypatch.setattr(git, "tracked_files", never)
    monkeypatch.setattr(git, "read_blobs", never)
    write_register(tmp_path, {"bearing.yaml": WIDE, "logo.png": "\x00"})  # not a repository
    assert [f.code for f in lint(tmp_path, OPTIONS).findings] == ["BRG-W301"]


def test_a_repository_whose_default_branch_cannot_be_named_runs_no_binary_check(
    tmp_path: Path,
) -> None:
    root = repo_with(tmp_path, {"logo.png": "\x00"}, bearing="mode: live\n")
    assert [f.code for f in lint(root, OPTIONS).findings] == ["BRG-W301"]


def test_a_binary_file_that_is_not_committed_is_not_seen(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"docs/notes.txt": "plain\n"})
    (root / "untracked.bin").write_bytes(b"\x00\x01")
    assert binary_paths(root) == []


def test_a_binary_file_removed_in_head_is_not_seen(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"logo.png": "\x00"})
    assert binary_paths(root) == ["logo.png"]
    run_git(root, "rm", "--quiet", "logo.png")
    run_git(root, "commit", "--quiet", "-m", "drop it")
    assert binary_paths(root) == []


def test_the_whole_repository_is_checked_not_only_the_register_folder(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "mono")
    commit(
        root,
        {
            "reg/bearing.yaml": MAIN,
            "reg/risks/R-0001-risk.yaml": risk(1)[1],
            "app/logo.png": "\x00",
        },
    )
    assert binary_paths(root / "reg") == ["app/logo.png"]


def test_a_path_with_a_control_character_is_escaped_in_the_output(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"bad\nname.bin": "\x00"})
    out = render(lint(root, OPTIONS))
    assert "bad\\nname.bin" in out
    assert "bad\nname" not in out


def test_a_repository_with_no_commits_has_no_tracked_files_to_check(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "fresh")
    (root / "logo.png").write_bytes(b"\x00")
    assert binary_paths(root) == []
    assert [f.code for f in lint(root, OPTIONS).findings] == []


def test_without_baseline_options_nothing_is_read(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"logo.png": "\x00"})
    assert lint(root).findings == ()


def test_a_tracked_symlink_is_not_a_regular_file_and_is_not_read(tmp_path: Path) -> None:
    root = init_repo(tmp_path / "links")
    (root / "link.bin").symlink_to("/bin/sh")
    commit(root, {"bearing.yaml": MAIN})
    assert binary_paths(root) == []


# -- a content read that fails is a skipped comparison, never a pass -----------------------------


def test_a_failed_blob_read_skips_the_baseline_and_hides_every_content_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = risk(1), risk(2, STOLEN_PLURAL)
    root = branch(tmp_path, (tree(old, ("logo.png", "\x00")),), tree(old, new))
    assert found(root, "BRG-W120") and found(root, "BRG-E109")
    monkeypatch.setattr(git, "read_blobs", lambda *args, **kwargs: None)
    codes = [f.code for f in lint(root, OPTIONS).findings]
    assert codes == ["BRG-W301"]
    required = [f.code for f in lint(root, BaselineOptions(require=True)).findings]
    assert required == ["BRG-E301"]


def test_a_failed_listing_of_head_in_a_repository_with_commits_skips_the_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = repo_with(tmp_path, {"logo.png": "\x00"})
    monkeypatch.setattr(git, "tracked_files", lambda root: None)
    assert [f.code for f in lint(root, OPTIONS).findings] == ["BRG-W301"]


# -- brg lint end to end -------------------------------------------------------------------------


def invoke(root: Path, *flags: str) -> tuple[int, str, str]:
    result = runner.invoke(app, ["lint", "--root", str(root), *flags])
    return result.exit_code, result.stdout, result.stderr


def test_the_cli_reports_a_warning_for_w120_and_exits_0(tmp_path: Path) -> None:
    old, new = risk(1), risk(2, STOLEN_PLURAL)
    root = branch(tmp_path, (tree(old),), tree(old, new))
    status, out, _ = invoke(root)
    assert status == 0
    assert out.startswith(f"warning BRG-W120 {new[0]}:4: ")


def test_the_cli_exits_1_for_e109_and_e202(tmp_path: Path) -> None:
    root = branch(
        tmp_path,
        (tree(risk(1, status="closed"), ("logo.png", "\x00")),),
        tree(risk(1, status="active")),
    )
    status, out, _ = invoke(root)
    assert status == 1
    assert "error BRG-E109 logo.png: " in out
    assert "error BRG-E202 risks/R-0001-risk.yaml:3: " in out


def test_no_output_or_log_carries_a_title_a_status_or_file_content(tmp_path: Path) -> None:
    old, new = risk(1, CANARY_TITLE), risk(2, CANARY_TITLE + "s")
    changed = risk(3, status="active")
    root = branch(
        tmp_path,
        (tree(old, risk(3, status="closed"), ("data.bin", "SECRETBYTES\x00")),),
        tree(old, new, changed),
    )
    status, out, err = invoke(root)
    assert status == 1
    for code in ("BRG-W120", "BRG-E202", "BRG-E109"):
        assert code in out
    for secret in ("Zebracorn", "SECRETBYTES", str(tmp_path)):
        assert secret not in out + err
    events = [json.loads(line) for line in err.splitlines() if line.startswith("{")]
    finished = [event for event in events if event.get("event") == "lint_finished"]
    assert finished
    assert set(finished[0]) == {
        "command",
        "exit_code",
        "errors",
        "warnings",
        "records",
        "event",
        "level",
        "logger",
        "request_id",
        "time",
    }


def test_explain_shows_the_three_rules_with_their_details() -> None:
    for code, words in [
        ("BRG-W120", ["difflib", "title_similarity", "hint"]),
        ("BRG-E202", ["merge-base", "closed", "superseded"]),
        ("BRG-E109", ["8,000", "binary_allow", "not committed"]),
    ]:
        result = runner.invoke(app, ["explain", code])
        assert result.exit_code == 0
        for word in words:
            assert word in result.stdout, (code, word)


def test_a_register_with_no_baseline_is_returned_as_it_is(tmp_path: Path) -> None:
    from bearing_register.lint.content import read_content
    from bearing_register.register import load_register

    write_register(tmp_path, tree(risk(1)))
    loaded = load_register(tmp_path)
    assert read_content(tmp_path, loaded) is loaded
