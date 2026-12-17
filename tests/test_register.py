"""load_register: records and problems, never an exception for a bad file, never a value echoed."""

from pathlib import Path

import pytest
from _records import CANARY, FIXTURES, fixture_text

from bearing_register.core.ids import RecordId, RecordType
from bearing_register.errors import RegisterFsError
from bearing_register.register import (
    AMBIGUOUS_VALUE,
    BAD_FILE_NAME,
    COMPUTED_VALUE,
    EXTRA_FIELD,
    SCHEMA_FAILURE,
    LoadedRecord,
    Problem,
    finding_order,
    load_register,
    locate,
)
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.control import Control
from bearing_register.schema.finding import Finding
from bearing_register.schema.issue import Issue
from bearing_register.schema.risk import Risk
from bearing_register.yamlio.loader import Mapping, Scalar, Sequence

RISK = RecordType.RISK
GOOD_RISK = fixture_text("minimal", RISK)


def put(root: Path, record_type: RecordType, name: str, text: str | bytes) -> Path:
    folder = root / record_type.folder
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return path


def only_problem(root: Path) -> Problem:
    result = load_register(root)
    assert result.records == ()
    (problem,) = result.problems
    assert CANARY not in repr(problem)
    return problem


# -- good registers ------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["minimal", "full"])
def test_a_clean_register_loads_one_record_of_each_type_in_order(kind: str) -> None:
    result = load_register(FIXTURES / kind)
    assert result.problems == ()
    assert [loaded.record_type for loaded in result.records] == list(RecordType)
    assert [type(loaded.record) for loaded in result.records] == [
        Risk,
        Issue,
        Finding,
        Control,
        Acceptance,
    ]
    assert [loaded.path for loaded in result.records] == [
        "risks/R-0001-stolen-password.yaml",
        "issues/I-0001-backup-restore-failed.yaml",
        "findings/F-0001-open-admin-port.yaml",
        "controls/C-0001-password-manager.yaml",
        "acceptances/A-0001-stolen-password.yaml",
    ]


def test_an_empty_register_loads_nothing(tmp_path: Path) -> None:
    result = load_register(tmp_path)
    assert (result.records, result.problems) == ((), ())


def test_a_register_folder_that_cant_be_opened_is_the_one_error_that_raises(
    tmp_path: Path,
) -> None:
    with pytest.raises(RegisterFsError):
        load_register(tmp_path / "missing")


# -- one problem per code ----------------------------------------------------------------------


def test_a_missing_required_field_is_e100_at_the_top_of_the_file(tmp_path: Path) -> None:
    text = "\n".join(line for line in GOOD_RISK.splitlines() if not line.startswith("title:"))
    put(tmp_path, RISK, "R-0001-x.yaml", text + "\n")
    problem = only_problem(tmp_path)
    assert (problem.code, problem.path, problem.field, problem.line) == (
        SCHEMA_FAILURE,
        "risks/R-0001-x.yaml",
        "title",
        1,
    )
    assert problem.message == "a required field is missing"


def test_an_unknown_field_is_e102_on_its_own_line_and_its_name_is_not_repeated(
    tmp_path: Path,
) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK + f"{CANARY}: yes\n")
    problem = only_problem(tmp_path)
    assert problem.code == EXTRA_FIELD
    assert problem.line == len(GOOD_RISK.splitlines()) + 1
    assert problem.field == ""
    assert problem.message == "this field is not part of the record format"


def test_an_unknown_field_in_a_block_names_the_block_and_the_key_line(tmp_path: Path) -> None:
    text = GOOD_RISK + f"response:\n  kind: mitigate\n  {CANARY}: x\n"
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field, problem.line) == (
        EXTRA_FIELD,
        "response",
        len(GOOD_RISK.splitlines()) + 3,
    )


def test_a_hand_written_computed_block_is_e108_on_the_computed_key_line(tmp_path: Path) -> None:
    text = GOOD_RISK + "computed:\n  tier: high\n  seed: 7\n"
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field) == (COMPUTED_VALUE, "computed")
    assert problem.line == len(GOOD_RISK.splitlines()) + 1
    assert problem.message == "computed values are written by brg, not by hand"


def test_a_value_nested_deep_under_computed_is_e108_on_the_computed_key_line(
    tmp_path: Path,
) -> None:
    text = GOOD_RISK + "computed:\n  a:\n    b:\n      c:\n        d: 1\n"
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field) == (COMPUTED_VALUE, "computed")
    assert problem.line == len(GOOD_RISK.splitlines()) + 1


def test_computed_null_is_e108_too(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK + "computed: null\n")
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field) == (COMPUTED_VALUE, "computed")
    assert problem.line == len(GOOD_RISK.splitlines()) + 1


def test_an_unquoted_ambiguous_value_is_e003(tmp_path: Path) -> None:
    text = GOOD_RISK.replace("owner: security", "owner: no")
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field) == (AMBIGUOUS_VALUE, "owner")
    assert problem.line == 6
    assert "quotes" in problem.message


def test_a_bad_value_is_e100_with_a_fixed_sentence_that_never_repeats_it(
    tmp_path: Path,
) -> None:
    text = GOOD_RISK.replace("likelihood: moderate", f"likelihood: {CANARY}")
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field, problem.line) == (SCHEMA_FAILURE, "likelihood", 7)
    assert CANARY not in problem.message
    assert problem.kind == ""


def test_a_missing_required_field_is_kind_missing(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK.replace("owner: security\n", ""))
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field, problem.kind) == (SCHEMA_FAILURE, "owner", "missing")


def test_only_a_missing_field_has_a_kind(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK + "colour: red\n")
    assert only_problem(tmp_path).kind == ""


def test_an_opportunity_risk_is_e100_with_the_not_supported_sentence(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK.replace("type: threat", "type: opportunity"))
    problem = only_problem(tmp_path)
    assert (problem.code, problem.field) == (SCHEMA_FAILURE, "type")
    assert problem.message == "opportunity risks aren't supported yet"


@pytest.mark.parametrize(
    "name",
    ["notes.md", "R-0001.yaml", "r-0001-x.yaml", "R-1-x.yaml", "R-0000-x.yaml", "R-0001-x.yml"],
)
def test_a_bad_file_name_is_e103(tmp_path: Path, name: str) -> None:
    put(tmp_path, RISK, name, GOOD_RISK)
    problem = only_problem(tmp_path)
    assert (problem.code, problem.path, problem.field, problem.line) == (
        BAD_FILE_NAME,
        f"risks/{name}",
        "",
        None,
    )


def test_an_id_prefix_that_doesnt_match_the_folder_is_e103(tmp_path: Path) -> None:
    put(tmp_path, RISK, "I-0001-x.yaml", fixture_text("minimal", RecordType.ISSUE))
    problem = only_problem(tmp_path)
    assert (problem.code, problem.path) == (BAD_FILE_NAME, "risks/I-0001-x.yaml")


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "BRG-E001"),
        (b"- just\n- a list\n", "BRG-E001"),
        (b"id: [unclosed\n", "BRG-E001"),
        (b"\xef\xbb\xbfid: R-0001\n", "BRG-E001"),
        (b"\xff\xfe\x00\x00", "BRG-E001"),
        (b"a: &x 1\nb: *x\n", "BRG-E002"),
        (b"a: 1\na: 2\n", "BRG-E002"),
        (b"a: !!str 1\n", "BRG-E002"),
        (b"x: " + b"a" * (256 * 1024) + b"\n", "BRG-E004"),
    ],
)
def test_a_file_the_loader_refuses_is_a_problem_with_the_loaders_code(
    tmp_path: Path, data: bytes, code: str
) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", data)
    problem = only_problem(tmp_path)
    assert problem.code == code
    assert problem.field == ""


def test_a_symlink_and_a_folder_in_a_record_folder_are_e004(tmp_path: Path) -> None:
    folder = tmp_path / "risks"
    folder.mkdir()
    target = tmp_path / "elsewhere.yaml"
    target.write_text(GOOD_RISK)
    (folder / "R-0001-link.yaml").symlink_to(target)
    (folder / "R-0002-dir.yaml").mkdir()
    result = load_register(tmp_path)
    assert result.records == ()
    assert [(problem.code, problem.path) for problem in result.problems] == [
        ("BRG-E004", "risks/R-0001-link.yaml"),
        ("BRG-E004", "risks/R-0002-dir.yaml"),
    ]


def test_a_symlinked_record_folder_is_an_e004_problem_at_the_folder(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (real / "R-0001-x.yaml").write_text(GOOD_RISK)
    root = tmp_path / "register"
    root.mkdir()
    (root / "risks").symlink_to(real)
    put(root, RecordType.ISSUE, "I-0001-x.yaml", fixture_text("minimal", RecordType.ISSUE))
    result = load_register(root)
    assert [(problem.code, problem.path, problem.line) for problem in result.problems] == [
        ("BRG-E004", "risks", None)
    ]
    assert [loaded.path for loaded in result.records] == ["issues/I-0001-x.yaml"]
    assert result.checked == 1


def test_a_record_folder_error_that_isnt_e004_still_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: object, record_type: RecordType) -> list[object]:
        raise RegisterFsError(record_type.folder, "can't be listed")

    monkeypatch.setattr("bearing_register.registerfs.RegisterFs.scan", refuse)
    with pytest.raises(RegisterFsError, match="can't be listed"):
        load_register(tmp_path)


def test_a_register_folder_that_cant_be_opened_still_raises(tmp_path: Path) -> None:
    with pytest.raises(RegisterFsError):
        load_register(tmp_path / "missing")


def test_file_ids_hold_the_name_id_of_every_file_that_parses_loaded_or_not(
    tmp_path: Path,
) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK)
    put(tmp_path, RISK, "R-0002-broken.yaml", b"id: [unclosed\n")
    put(tmp_path, RISK, "notes.md", "not a record")
    result = load_register(tmp_path)
    assert result.file_ids == {RecordId("R", 1), RecordId("R", 2)}
    assert [loaded.path for loaded in result.records] == ["risks/R-0001-x.yaml"]


def test_a_loaded_record_keeps_its_tree_for_lines(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK)
    (loaded,) = load_register(tmp_path).records
    assert locate(loaded.tree, ("id",), "")[0] == 1


def test_finding_order_puts_config_then_record_types_then_path_line_and_code() -> None:
    placed = [
        ("appetite.yaml", 1, "BRG-E005"),
        ("bearing.yaml", 9, "BRG-E005"),
        ("roles.yaml", 2, "BRG-E005"),
        ("risks/R-0001-a.yaml", 3, "BRG-E100"),
        ("risks/R-0001-a.yaml", 3, "BRG-E104"),
        ("risks/R-0002-b.yaml", None, "BRG-E004"),
        ("issues/I-0001-a.yaml", 1, "BRG-E100"),
        (None, None, "BRG-E310"),
    ]
    shuffled = [placed[i] for i in (7, 3, 6, 0, 5, 2, 4, 1)]
    assert sorted(shuffled, key=lambda item: finding_order(*item)) == [
        placed[1],
        placed[2],
        placed[0],
        placed[3],
        placed[4],
        placed[5],
        placed[6],
        placed[7],
    ]


def test_every_problem_in_a_file_is_reported(tmp_path: Path) -> None:
    text = GOOD_RISK.replace("likelihood: moderate", "likelihood: nope") + "colour: red\n"
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    result = load_register(tmp_path)
    assert sorted(problem.code for problem in result.problems) == [SCHEMA_FAILURE, EXTRA_FIELD]


def test_a_bad_file_does_not_stop_the_good_ones(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-good.yaml", GOOD_RISK)
    put(tmp_path, RISK, "R-0002-bad.yaml", b"\x00\x01")
    result = load_register(tmp_path)
    assert [loaded.path for loaded in result.records] == ["risks/R-0001-good.yaml"]
    assert [problem.path for problem in result.problems] == ["risks/R-0002-bad.yaml"]


def test_problems_in_one_file_come_back_in_line_order_not_model_order(tmp_path: Path) -> None:
    kept = [
        line for line in GOOD_RISK.splitlines() if not line.startswith(("created:", "likelihood:"))
    ]
    text = "created: nope\nlikelihood: nope\n" + "\n".join(kept) + "\n"
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    result = load_register(tmp_path)
    assert [(problem.field, problem.line) for problem in result.problems] == [
        ("created", 1),
        ("likelihood", 2),
    ]


# -- line numbers --------------------------------------------------------------------------------


NESTED = (
    "assessment:\n"
    "  inherent:\n"
    "    likelihood: high\n"
    "    fair:\n"
    "      magnitude_usd:\n"
    "        minimum: 1\n"
    "        maximum: -5\n"
)
LIST_ITEM = (
    "treatment:\n"
    "  actions:\n"
    "    - description: first\n"
    "      milestones:\n"
    "        - description: one\n"
    "          due_on: 2026-12-02\n"
    "        - description: two\n"
    "          due_on: not-a-date\n"
)


def test_an_error_inside_an_optional_nested_block_points_at_the_deepest_key(
    tmp_path: Path,
) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK + NESTED)
    problem = only_problem(tmp_path)
    base = len(GOOD_RISK.splitlines())
    assert problem.field == "assessment.inherent.fair.magnitude_usd.maximum"
    assert problem.line == base + 7
    assert problem.code == SCHEMA_FAILURE


def test_an_error_inside_a_list_item_points_at_the_item_key_and_numbers_it(
    tmp_path: Path,
) -> None:
    put(tmp_path, RISK, "R-0001-x.yaml", GOOD_RISK + LIST_ITEM)
    problem = only_problem(tmp_path)
    base = len(GOOD_RISK.splitlines())
    assert problem.field == "treatment.actions[0].milestones[1].due_on"
    assert problem.line == base + 8


def test_a_missing_nested_field_points_at_the_item_that_lacks_it(tmp_path: Path) -> None:
    text = GOOD_RISK + LIST_ITEM.replace("          due_on: not-a-date\n", "")
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    problem = only_problem(tmp_path)
    base = len(GOOD_RISK.splitlines())
    assert problem.field == "treatment.actions[0].milestones[1].due_on"
    assert problem.line == base + 7  # the item's own first line
    assert problem.message == "a required field is missing"


def _tree() -> Mapping:
    leaf = Scalar("x", 9, "plain")
    item = Mapping({"due_on": leaf}, {"due_on": 9}, 8)
    other = Mapping({"due_on": leaf}, {"due_on": 11}, 10)
    milestones = Sequence((item, other), 7)
    action = Mapping({"milestones": milestones}, {"milestones": 7}, 6)
    actions = Sequence((action,), 5)
    treatment = Mapping({"actions": actions}, {"actions": 5}, 5)
    return Mapping({"treatment": treatment}, {"treatment": 4}, 1)


def test_locate_skips_segments_that_are_not_steps_in_the_tree() -> None:
    root = _tree()
    plain = ("treatment", "actions", 0, "milestones", 1, "due_on")
    assert locate(root, plain, "bad_date") == (11, "treatment.actions[0].milestones[1].due_on")
    tagged = (
        "treatment",
        "function-before[parse(), Items]",
        "actions",
        0,
        "list[Milestone]",
        "milestones",
        1,
        "due_on",
    )
    assert locate(root, tagged, "bad_date") == (11, "treatment.actions[0].milestones[1].due_on")
    assert locate(root, ("treatment", "union[a,b]", "actions"), "x") == (5, "treatment.actions")


def test_locate_falls_back_to_the_nearest_ancestor() -> None:
    root = _tree()
    assert locate(root, ("treatment", "actions", 0, "owner"), "missing") == (
        6,
        "treatment.actions[0].owner",
    )
    assert locate(root, ("treatment", "actions", 0, "owner"), "bad_role") == (
        6,
        "treatment.actions[0]",
    )
    assert locate(root, ("title",), "missing") == (1, "title")
    assert locate(root, ("treatment", "actions", 5), "too_long") == (5, "treatment.actions")


def test_locate_leaves_the_unknown_key_out_of_the_field_path() -> None:
    root = Mapping(
        {"response": Mapping({"zzz": Scalar("x", 3, "plain")}, {"zzz": 3}, 2)},
        {"response": 2},
        1,
    )
    assert locate(root, ("response", "zzz"), "extra_forbidden") == (3, "response")


# -- never echo a value --------------------------------------------------------------------------


def test_no_problem_repeats_a_value_or_an_unknown_key_from_the_file(tmp_path: Path) -> None:
    text = (
        GOOD_RISK.replace("likelihood: moderate", f"likelihood: {CANARY}")
        .replace("created: 2026-12-02", f"created: {CANARY}")
        .replace("owner: security", f"owner: {CANARY}")
        + f"{CANARY}: {CANARY}\n"
        + f"related: [{CANARY}]\n"
        + f"tags: [{CANARY}]\n"
        + f"dpia: {CANARY} {CANARY}\n"  # a link with a space in it
        + f"fair:\n  magnitude_usd:\n    maximum: {CANARY}\n"
    )
    put(tmp_path, RISK, "R-0001-x.yaml", text)
    result = load_register(tmp_path)
    assert len(result.problems) >= 7
    assert CANARY not in repr(result)


def test_the_file_name_is_not_echoed_in_a_problem_message(tmp_path: Path) -> None:
    put(tmp_path, RISK, f"{CANARY}.yaml", GOOD_RISK)
    result = load_register(tmp_path)
    (problem,) = result.problems
    assert CANARY not in problem.message
    assert problem.code == BAD_FILE_NAME


# -- stable order --------------------------------------------------------------------------------


def _build(root: Path, names: list[str], bad: list[str]) -> None:
    for name in names:
        put(root, RISK, name, GOOD_RISK.replace("R-0001", name[:6]))
    for name in bad:
        put(root, RISK, name, GOOD_RISK.replace("title:", "name:"))
    put(root, RecordType.ISSUE, "I-0001-bad.yaml", b"x: [")
    put(root, RecordType.CONTROL, "C-0001-bad.yaml", b"x: [")


def test_records_and_problems_come_back_sorted_and_the_same_every_time(tmp_path: Path) -> None:
    good = [f"R-{n:04d}-x.yaml" for n in range(1, 8)]
    bad = [f"R-{n:04d}-bad.yaml" for n in range(20, 24)]
    orders = [
        (good[::2] + good[1::2][::-1], bad[1::2] + bad[::2]),
        (good[::-1], bad[::-1]),
    ]
    results = []
    for index, (order, other) in enumerate(orders):
        root = tmp_path / f"register-{index}"
        root.mkdir()
        _build(root, order, other)
        results.append(load_register(root))
    first, second = results
    assert first == second
    assert [loaded.path for loaded in first.records] == [f"risks/{name}" for name in good]
    assert all(isinstance(loaded, LoadedRecord) for loaded in first.records)
    kinds = [problem.path.split("/")[0] for problem in first.problems]
    # each bad risk file has two problems: no title, and an unknown `name`
    assert kinds == ["risks"] * len(bad) * 2 + ["issues", "controls"]
    risk_problems = [p for p in first.problems if p.path.startswith("risks/")]
    assert risk_problems == sorted(risk_problems, key=lambda p: (p.path, p.line or 0, p.code))


def test_checked_counts_every_record_file_scanned_loaded_or_not_and_no_config_file(
    tmp_path: Path,
) -> None:
    (tmp_path / "bearing.yaml").write_text("mode: live\n")
    put(tmp_path, RISK, "R-0001-a.yaml", GOOD_RISK)
    put(tmp_path, RISK, "R-0002-b.yaml", "title: [unclosed\n")
    put(tmp_path, RISK, "notes.md", "x")
    loaded = load_register(tmp_path)
    assert (len(loaded.records), loaded.checked) == (1, 3)


# -- the trees and names the text rules read (E410) ----------------------------------------------


def test_every_file_whose_yaml_parsed_keeps_its_tree_loaded_or_not(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-good.yaml", GOOD_RISK)
    put(tmp_path, RISK, "R-0002-extra.yaml", GOOD_RISK.replace("R-0001", "R-0002") + "extra: 1\n")
    put(tmp_path, RISK, "R-0003-notyaml.yaml", "a: [b\n")
    (tmp_path / "bearing.yaml").write_text("mode: live\n", encoding="utf-8")
    (tmp_path / "roles.yaml").write_text("roles: 3\n", encoding="utf-8")
    (tmp_path / "appetite.yaml").write_text("default: [\n", encoding="utf-8")
    result = load_register(tmp_path)
    assert {(parsed.path, parsed.loaded) for parsed in result.trees} == {
        ("bearing.yaml", True),
        ("roles.yaml", False),
        ("risks/R-0001-good.yaml", True),
        ("risks/R-0002-extra.yaml", False),
    }
    assert all(isinstance(parsed.tree, Mapping) for parsed in result.trees)


def test_every_scanned_file_name_is_kept_even_a_malformed_one(tmp_path: Path) -> None:
    put(tmp_path, RISK, "R-0001-good.yaml", GOOD_RISK)
    put(tmp_path, RISK, "Not A Record.yaml", GOOD_RISK)
    put(tmp_path, RISK, "stray.txt", "x")
    result = load_register(tmp_path)
    assert sorted(result.names) == [
        "risks/Not A Record.yaml",
        "risks/R-0001-good.yaml",
        "risks/stray.txt",
    ]
    assert result.checked == 3


def test_a_register_with_nothing_in_it_has_no_trees_and_no_names(tmp_path: Path) -> None:
    result = load_register(tmp_path)
    assert result.trees == ()
    assert result.names == ()
