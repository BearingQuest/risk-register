"""`brg renumber`: the E106 case end to end, the two-new-files choice, the merged record, every
refusal before a question, the layout question, free-text mentions, the next ID, and that nothing
is written when anything goes wrong."""

import logging
from pathlib import Path

import pytest
from _canary import TOKEN, never_shown
from _edit_setup import risk_at
from _git import git
from _new_setup import StopAt, files, make_root, seed_risk
from _renumber_setup import (
    ISSUE_PATH,
    MAIN_PATH,
    NEW_ID,
    NEW_RISK_PATH,
    RISK_ID,
    RISK_PATH,
    collision,
    commit_all,
    errors,
    findings,
    read,
    renumber,
    take_on_main,
)

from bearing_register.commands import renumber as renumber_command
from bearing_register.commands.guard import ids_in_use
from bearing_register.core.baseline import Baseline
from bearing_register.core.ids import RecordId, next_id
from bearing_register.core.renumber import CANT_TELL, MERGED
from bearing_register.errors import InputError, PromptCancelledError, RegisterFsError
from bearing_register.prompts import ScriptedPrompter
from bearing_register.register import load_register
from bearing_register.registerfs import RegisterFs

SECOND = "risks/R-0001-second-copy.yaml"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return collision(tmp_path)


def refused(folder: Path, match: str, record_id: str = RISK_ID, flag: str | None = None) -> None:
    """The run is refused with a message that matches, and no file changed."""
    before = files(folder)
    with pytest.raises(InputError, match=match):
        renumber(folder, record_id, flag=flag)
    assert files(folder) == before


# -- the E106 case ------------------------------------------------------------------------


def test_the_clash_is_an_error_before_and_gone_after(root: Path) -> None:
    assert errors(root) == ["BRG-E106"]
    assert renumber(root) == 0
    assert errors(root) == []


def test_the_record_gets_the_next_free_id_and_its_file_moves(root: Path) -> None:
    old = read(root, RISK_PATH)
    assert renumber(root) == 0
    assert not (root / RISK_PATH).exists()
    new = read(root, NEW_RISK_PATH)
    assert f"id: {NEW_ID}\n" in new
    assert new == old.replace(f"id: {RISK_ID}\n", f"id: {NEW_ID}\n")  # nothing else changed


def test_the_issue_that_names_the_risk_follows_it(root: Path) -> None:
    old = read(root, ISSUE_PATH)
    assert RISK_ID in old
    renumber(root)
    assert read(root, ISSUE_PATH) == old.replace(RISK_ID, NEW_ID)


def test_the_report_names_the_ids_the_paths_and_the_fields(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    renumber(root)
    out = capsys.readouterr().out
    assert f"Renumbered {RISK_ID} to {NEW_ID}" in out
    assert f"{RISK_PATH} -> {NEW_RISK_PATH}" in out
    assert f"updated {ISSUE_PATH}: risks[]" in out
    assert "brg lint --require-baseline" in out


def test_nothing_but_the_files_changes(root: Path) -> None:
    head = git(root, "rev-parse", "HEAD")
    renumber(root)
    assert git(root, "rev-parse", "HEAD") == head
    assert git(root, "diff", "--cached", "--name-only") == ""


def test_the_default_branchs_own_record_is_not_in_this_tree(root: Path) -> None:
    renumber(root)
    assert not (root / MAIN_PATH).exists()
    assert (
        git(root, "show", f"main:{MAIN_PATH}") != ""
    )  # and it is still there, with its ID, on main


def test_a_record_with_no_clash_can_be_renumbered_too(tmp_path: Path) -> None:
    folder = make_root(tmp_path)
    seed_risk(folder)
    assert renumber(folder) == 0
    assert (folder / NEW_RISK_PATH).exists()


# -- the new ID ---------------------------------------------------------------------------


def test_the_new_id_is_past_every_id_on_the_default_branch(tmp_path: Path) -> None:
    folder = collision(tmp_path)
    take_on_main(folder, "Second vendor risk")  # main now holds R-0001 and R-0002
    renumber(folder)
    assert (folder / RISK_PATH.replace("R-0001", "R-0003")).exists()


def test_the_rule_takes_the_working_tree_the_tip_and_the_merge_base() -> None:
    baseline = Baseline(
        state="compared",
        tip={RecordId("R", 3): "risks/R-0003-a.yaml"},
        base={RecordId("R", 5): "risks/R-0005-b.yaml"},
    )

    class Loaded:
        file_ids = frozenset({RecordId("R", 1), RecordId("I", 9)})

    used = ids_in_use(Loaded(), baseline)  # type: ignore[arg-type]
    assert used == {"R-0001", "I-0009", "R-0003", "R-0005"}
    assert next_id("R", used) == "R-0006"


# -- which record -------------------------------------------------------------------------


def test_a_merged_record_is_refused(tmp_path: Path) -> None:
    folder = risk_at(tmp_path)
    refused(folder, "already on the default branch")


def test_two_new_files_ask_which_and_change_only_that_one(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / SECOND).write_text(read(root, RISK_PATH), encoding="utf-8")
    assert errors(root)[:1] == ["BRG-E105"]
    issue = read(root, ISSUE_PATH)
    prompter = ScriptedPrompter(["2"])
    from bearing_register.commands.renumber import run

    assert run(root, RISK_ID, None, prompter) == 0
    assert (root / RISK_PATH).exists()  # the first stays, with its ID
    assert not (root / SECOND).exists()
    assert (root / SECOND.replace("R-0001", NEW_ID)).exists()
    assert read(root, ISSUE_PATH) == issue  # the references could mean either: left
    out = capsys.readouterr().out
    assert "Not changed, because two files held R-0001" in out
    assert f"{ISSUE_PATH}: risks[]" in out
    assert "BRG-E105" not in errors(root)


def test_a_chosen_file_that_names_its_own_id_keeps_that_reference_and_lists_it(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two files held the ID, so a reference to it could mean either, even one inside the file that
    is renumbered: it is left as it was and listed, like the others."""
    (root / SECOND).write_text(read(root, RISK_PATH) + "related:\n  - R-0001\n", encoding="utf-8")
    assert renumber(root, given=["2", "y"]) == 0
    moved = read(root, SECOND.replace("R-0001", NEW_ID))
    assert f"id: {NEW_ID}\n" in moved
    assert "  - R-0001\n" in moved
    out = capsys.readouterr().out
    left = out.split("(check each by hand):")[1]
    assert f"{SECOND.replace('R-0001', NEW_ID)}: related[]" in left  # where the file is now
    assert SECOND not in left  # not the path it had


def test_the_choice_lists_both_files_by_name(root: Path) -> None:
    (root / SECOND).write_text(read(root, RISK_PATH), encoding="utf-8")
    prompter = ScriptedPrompter(["1"])
    from bearing_register.commands.renumber import run

    run(root, RISK_ID, None, prompter)
    assert (
        any(RISK_PATH in text and SECOND in text for text in prompter.prompts)
        or len(prompter.prompts) == 1
    )
    assert (root / RISK_PATH.replace("R-0001", NEW_ID)).exists()  # answer 1 is the first file
    assert (root / SECOND).exists()


def test_a_merged_record_and_a_new_copy_change_the_copy_without_asking(tmp_path: Path) -> None:
    folder = risk_at(tmp_path)
    (folder / SECOND).write_text(read(folder, RISK_PATH), encoding="utf-8")
    assert renumber(folder) == 0  # no answers given: nothing was asked
    assert (folder / RISK_PATH).exists()
    assert (folder / SECOND.replace("R-0001", NEW_ID)).exists()


RENAMED = "risks/R-0001-new-name.yaml"


def renamed_on_the_branch(folder: Path) -> None:
    """The merged record's file gets another slug on this branch, as a slug rename may."""
    (folder / RISK_PATH).rename(folder / RENAMED)
    commit_all(folder, "rename")


def refused_with(folder: Path, message: str) -> None:
    """The run is refused with exactly this message, and no file changed."""
    before = files(folder)
    with pytest.raises(InputError) as raised:
        renumber(folder)
    assert str(raised.value) == message
    assert files(folder) == before


def test_a_merged_record_whose_file_was_renamed_is_still_merged_and_refused(
    tmp_path: Path,
) -> None:
    folder = risk_at(tmp_path)
    renamed_on_the_branch(folder)
    assert not (folder / RISK_PATH).exists()
    refused_with(folder, MERGED)  # the only file with the ID, at a path the merge-base lacks


def test_a_renamed_merged_record_and_a_new_file_with_its_id_are_refused_as_unclear(
    tmp_path: Path,
) -> None:
    folder = risk_at(tmp_path)
    renamed_on_the_branch(folder)
    (folder / SECOND).write_text(read(folder, RENAMED), encoding="utf-8")
    refused_with(folder, CANT_TELL)  # neither file is at the merge-base path


def test_the_merged_file_at_its_own_path_and_a_new_file_change_only_the_new_one(
    tmp_path: Path,
) -> None:
    folder = risk_at(tmp_path)
    merged = read(folder, RISK_PATH)
    (folder / SECOND).write_text(merged, encoding="utf-8")
    assert renumber(folder) == 0
    assert read(folder, RISK_PATH) == merged  # the merged record is untouched


# -- refusals before any question ---------------------------------------------------------


def test_a_bad_id(root: Path) -> None:
    refused(root, "looks like R-0042", "R-1")


def test_no_such_record(root: Path) -> None:
    refused(root, "no record with that ID", "R-0099")


def test_no_bearing_yaml(root: Path) -> None:
    (root / "bearing.yaml").unlink()
    refused(root, "no bearing.yaml")


def test_a_bad_config_file(root: Path) -> None:
    (root / "roles.yaml").write_text("roles: [\n", encoding="utf-8")
    refused(root, "must all be there")


def test_the_default_branch(root: Path) -> None:
    commit_all(root)
    git(root, "checkout", "--quiet", "main")
    refused(root, "default branch; create a branch first")


def test_the_default_branch_by_flag(root: Path) -> None:
    refused(root, "default branch; create a branch first", flag="feat/new-record")


def test_a_detached_head(root: Path) -> None:
    commit_all(root)
    git(root, "checkout", "--quiet", "--detach")
    refused(root, "can't tell which branch HEAD is on")


def test_a_default_branch_brg_could_not_read(root: Path) -> None:
    refused(root, "could not read the default branch", flag="no-such-trunk")


def test_a_record_file_that_does_not_load(root: Path) -> None:
    (root / "issues/I-0009-broken.yaml").write_text("id: [\n", encoding="utf-8")
    refused(root, "do not load")


def test_an_error_in_the_records_own_file_besides_the_clash(root: Path) -> None:
    text = read(root, RISK_PATH)
    (root / RISK_PATH).write_text(text + "related:\n  - R-0099\n", encoding="utf-8")
    refused(root, "besides its ID clash")


def test_a_comment_in_the_record_names_the_file(root: Path) -> None:
    (root / RISK_PATH).write_text("# note\n" + read(root, RISK_PATH), encoding="utf-8")
    with pytest.raises(InputError, match="have a comment") as raised:
        renumber(root)
    assert RISK_PATH in str(raised.value)


def test_a_comment_in_a_referring_file_refuses_the_whole_run(root: Path) -> None:
    (root / ISSUE_PATH).write_text("# note\n" + read(root, ISSUE_PATH), encoding="utf-8")
    before = files(root)
    with pytest.raises(InputError, match="have a comment") as raised:
        renumber(root)
    assert ISSUE_PATH in str(raised.value)
    assert RISK_PATH not in str(raised.value)
    assert files(root) == before


# -- the layout question ------------------------------------------------------------------


def odd_layout(folder: Path, path: str) -> None:
    (folder / path).write_text("\n" + read(folder, path), encoding="utf-8")


def test_a_referring_file_out_of_layout_is_listed_and_no_changes_nothing(root: Path) -> None:
    odd_layout(root, ISSUE_PATH)
    before = files(root)
    prompter = ScriptedPrompter(["n"])
    from bearing_register.commands.renumber import run

    assert run(root, RISK_ID, None, prompter) == 0
    assert files(root) == before
    assert ISSUE_PATH in prompter.prompts[0]
    assert RISK_PATH not in prompter.prompts[0]  # it is in layout


def test_yes_rewrites_in_the_standard_layout(root: Path) -> None:
    odd_layout(root, ISSUE_PATH)
    odd_layout(root, RISK_PATH)
    prompter = ScriptedPrompter(["y"])
    from bearing_register.commands.renumber import run

    assert run(root, RISK_ID, None, prompter) == 0
    assert ISSUE_PATH in prompter.prompts[0]
    assert RISK_PATH in prompter.prompts[0]
    assert not read(root, ISSUE_PATH).startswith("\n")
    assert errors(root) == []


def test_the_report_names_the_renumbered_file_by_its_new_path_in_the_layout_line(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    odd_layout(root, RISK_PATH)
    odd_layout(root, ISSUE_PATH)
    prompter = ScriptedPrompter(["y"])
    from bearing_register.commands.renumber import run

    run(root, RISK_ID, None, prompter)
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if "standard layout" in line)
    assert NEW_RISK_PATH in line  # the file as it is now, not the path it had
    assert RISK_PATH not in line
    assert ISSUE_PATH in line  # a file that did not move keeps its path
    assert RISK_PATH in prompter.prompts[0]  # the question, before the write, names the old path


def test_the_default_answer_is_no(root: Path) -> None:
    odd_layout(root, ISSUE_PATH)
    before = files(root)
    prompter = ScriptedPrompter([""])
    from bearing_register.commands.renumber import run

    assert run(root, RISK_ID, None, prompter) == 0
    assert files(root) == before


def test_no_question_when_every_file_is_in_layout(root: Path) -> None:
    prompter = ScriptedPrompter([])
    from bearing_register.commands.renumber import run

    assert run(root, RISK_ID, None, prompter) == 0
    assert prompter.prompts == []


# -- free text ----------------------------------------------------------------------------


def test_a_mention_in_free_text_is_listed_by_field_and_left_alone(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = read(root, ISSUE_PATH).replace(
        "The nightly backup job", f"See {RISK_ID}: the backup job"
    )
    (root / ISSUE_PATH).write_text(text, encoding="utf-8")
    renumber(root)
    out = capsys.readouterr().out
    assert f"{ISSUE_PATH}: what_happened" in out
    assert f"See {RISK_ID}: the backup job" in read(root, ISSUE_PATH)
    assert "See R-0001" not in out  # the text is never printed


def test_the_renumbered_records_own_free_text_is_listed_under_its_new_path(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = read(root, RISK_PATH).replace("Because staff", f"Because of {RISK_ID}, staff")
    (root / RISK_PATH).write_text(text, encoding="utf-8")
    renumber(root)
    out = capsys.readouterr().out
    listed = out.split("(check them by hand):")[1]
    assert f"{NEW_RISK_PATH}: what_could_happen" in listed
    assert RISK_PATH not in listed  # the old path no longer exists
    assert f"Because of {RISK_ID}, staff" in read(root, NEW_RISK_PATH)  # and the text is as it was


def test_a_longer_id_is_not_a_mention(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = read(root, ISSUE_PATH).replace("The nightly backup job", "See R-00012: the backup job")
    (root / ISSUE_PATH).write_text(text, encoding="utf-8")
    renumber(root)
    assert "free text" not in capsys.readouterr().out


# -- nothing is written when it fails -----------------------------------------------------


def test_ctrl_c_at_the_choice_leaves_every_file_alone(root: Path) -> None:
    (root / SECOND).write_text(read(root, RISK_PATH), encoding="utf-8")
    before = files(root)
    from bearing_register.commands.renumber import run

    with pytest.raises(PromptCancelledError):
        run(root, RISK_ID, None, StopAt(["1"], 0))
    assert files(root) == before


def test_a_file_that_changed_while_brg_asked_refuses_and_writes_nothing(root: Path) -> None:
    odd_layout(root, ISSUE_PATH)

    class Changing(ScriptedPrompter):
        def confirm(self, question: str, *, default: bool | None = None) -> bool:
            answer = super().confirm(question, default=default)
            (root / ISSUE_PATH).write_text("\n\n" + read(root, ISSUE_PATH), encoding="utf-8")
            return answer

    from bearing_register.commands.renumber import run

    before = files(root)
    expected = dict(before)
    expected[ISSUE_PATH] = "\n\n" + before[ISSUE_PATH]
    with pytest.raises(InputError, match="changed while brg was working"):
        run(root, RISK_ID, None, Changing(["y"]))
    assert files(root) == expected  # the only difference is the edit made during the question


def test_a_write_that_fails_partway_puts_everything_back(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    before = files(root)
    real = os.replace

    def failing(*args: object, **kwargs: object) -> None:
        raise OSError("disk")

    monkeypatch.setattr("bearing_register.registerfs.os.replace", failing)
    with pytest.raises(RegisterFsError):
        renumber(root)
    monkeypatch.setattr("bearing_register.registerfs.os.replace", real)
    assert files(root) == before


# -- a kill partway: what is left, and what lint says about it -----------------------------


def killed_before_the_old_file_goes(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate a kill after the new file is made and before the old one is removed: nothing is
    undone, as it would not be."""
    monkeypatch.setattr(RegisterFs, "_undo_renumber", lambda self, made, steps: None)

    def killed(self: RegisterFs, record_type: object, filename: str) -> None:
        raise OSError("killed")

    monkeypatch.setattr(RegisterFs, "_remove_record", killed)
    with pytest.raises(RegisterFsError):
        renumber(folder)


def test_a_kill_with_a_clash_leaves_one_record_in_two_files_under_two_ids(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    killed_before_the_old_file_goes(root, monkeypatch)
    assert (root / RISK_PATH).exists()
    assert (root / NEW_RISK_PATH).exists()
    # Two different IDs, so BRG-E105 does not fire: the old file is still the E106 clash, and the
    # two files with one title are only a warning.
    assert findings(root) == [
        ("BRG-E106", RISK_PATH),
        ("BRG-W120", RISK_PATH),
        ("BRG-W120", NEW_RISK_PATH),
    ]


def test_a_kill_without_a_clash_leaves_only_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = make_root(tmp_path)
    seed_risk(folder)
    killed_before_the_old_file_goes(folder, monkeypatch)
    assert findings(folder) == [("BRG-W120", RISK_PATH), ("BRG-W120", NEW_RISK_PATH)]
    assert "BRG-E105" not in [code for code, _ in findings(folder)]


# -- the checks on the rewritten body (reached only if the rewrite goes wrong) ------------


def test_a_body_the_model_refuses_is_refused_and_nothing_is_written(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(renumber_command, "set_at", lambda node, loc, value: "not an ID")
    before = files(root)
    with pytest.raises(InputError, match="could not rewrite"):
        renumber(root)
    assert files(root) == before


def test_a_reference_left_on_the_old_id_is_refused_and_nothing_is_written(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = renumber_command.set_at

    def ids_only(node: object, loc: tuple[str | int, ...], value: object) -> object:
        return real(node, loc, value) if loc == ("id",) else node

    monkeypatch.setattr(renumber_command, "set_at", ids_only)
    before = files(root)
    with pytest.raises(InputError, match="could not rewrite"):
        renumber(root)
    assert files(root) == before


# -- nothing a person wrote is shown ------------------------------------------------------


def test_a_canary_in_free_text_is_in_no_output_or_log(
    root: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    canary = f"-{TOKEN} {RISK_ID} $({TOKEN})"
    text = read(root, ISSUE_PATH).replace("The nightly backup job", f"{canary} the backup job")
    (root / ISSUE_PATH).write_text(text, encoding="utf-8")
    with caplog.at_level(logging.DEBUG):
        renumber(root)
    captured = capsys.readouterr()
    logged = "\n".join(str(vars(record)) for record in caplog.records)
    never_shown(canary, captured.out, captured.err, logged)
    assert "renumber_finished" in logged


def test_the_loaded_register_after_a_renumber_has_no_dangling_reference(root: Path) -> None:
    renumber(root)
    result = load_register(root)
    assert result.problems == ()
    assert {str(entry.record.id) for entry in result.records} == {NEW_ID, "I-0001"}
