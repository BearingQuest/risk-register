"""load_register with config files: E005, E112, adopter categories, order, no echoed value."""

import os
from pathlib import Path

import pytest
from _records import CANARY, fixture_text

from bearing_register.core.ids import RecordType
from bearing_register.register import (
    CATEGORY_CLASH,
    CONFIG_FAILURE,
    SCHEMA_FAILURE,
    Problem,
    load_register,
)
from bearing_register.yamlio.loader import MAX_BYTES

CONFIG = Path(__file__).parent / "fixtures" / "config"
MINIMAL_RISK = fixture_text("minimal", RecordType.RISK)
SHIPPED = "identity-and-access"
NEW = "physical-security"

ROLES = (CONFIG / "minimal" / "roles.yaml").read_text(encoding="utf-8")
APPETITE = (CONFIG / "minimal" / "appetite.yaml").read_text(encoding="utf-8")


def write(root: Path, name: str, text: str | bytes) -> None:
    (root / name).write_bytes(text if isinstance(text, bytes) else text.encode())


def risk_in(root: Path, category: str) -> None:
    folder = root / "risks"
    folder.mkdir(exist_ok=True)
    text = MINIMAL_RISK.rstrip("\n") + f"\ncategory: {category}\n"
    (folder / "R-0001-first.yaml").write_text(text, encoding="utf-8")


def only(root: Path) -> Problem:
    (problem,) = load_register(root).problems
    assert CANARY not in repr(problem)
    return problem


# -- good registers ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["minimal", "full"])
def test_each_config_set_loads_clean_with_all_three_models(kind: str) -> None:
    result = load_register(CONFIG / kind)
    assert result.problems == ()
    assert result.bearing is not None
    assert result.roles is not None
    assert result.appetite is not None


def test_a_register_with_no_config_files_is_not_a_problem_in_m1(tmp_path: Path) -> None:
    result = load_register(tmp_path)
    assert result.problems == ()
    assert (result.bearing, result.roles, result.appetite) == (None, None, None)


def test_each_config_file_is_optional_on_its_own(tmp_path: Path) -> None:
    write(tmp_path, "appetite.yaml", APPETITE)
    result = load_register(tmp_path)
    assert result.problems == ()
    assert result.appetite is not None
    assert result.bearing is None
    assert result.roles is None


# -- adopter categories reach the records -----------------------------------------------------


def test_a_record_may_use_a_category_that_bearing_yaml_adds(tmp_path: Path) -> None:
    (tmp_path / "bearing.yaml").write_text(
        (CONFIG / "full" / "bearing.yaml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    risk_in(tmp_path, NEW)
    result = load_register(tmp_path)
    assert result.problems == ()
    assert [loaded.record.category for loaded in result.records] == [NEW]  # type: ignore[union-attr]


def test_a_shipped_category_still_works_when_bearing_yaml_adds_others(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", (CONFIG / "full" / "bearing.yaml").read_bytes())
    risk_in(tmp_path, SHIPPED)
    assert load_register(tmp_path).problems == ()


def test_an_unknown_category_is_still_e100_with_or_without_bearing_yaml(tmp_path: Path) -> None:
    risk_in(tmp_path, NEW)
    without = only(tmp_path)
    assert (without.code, without.path, without.field) == (
        SCHEMA_FAILURE,
        "risks/R-0001-first.yaml",
        "category",
    )
    write(tmp_path, "bearing.yaml", "mode: live\n")
    assert only(tmp_path).code == SCHEMA_FAILURE
    assert load_register(tmp_path).records == ()


def test_a_renamed_category_keeps_its_id_so_records_are_unaffected(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", (CONFIG / "full" / "bearing.yaml").read_bytes())
    risk_in(tmp_path, SHIPPED)  # renamed in the full fixture; the id is what records use
    assert load_register(tmp_path).problems == ()


def test_an_appetite_entry_may_key_an_adopter_category(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", (CONFIG / "full" / "bearing.yaml").read_bytes())
    write(tmp_path, "appetite.yaml", (CONFIG / "full" / "appetite.yaml").read_bytes())
    assert load_register(tmp_path).problems == ()
    (tmp_path / "bearing.yaml").unlink()
    problem = only(tmp_path)
    assert (problem.code, problem.path, problem.field) == (
        CONFIG_FAILURE,
        "appetite.yaml",
        "categories.<key>",
    )


# -- E005: the file doesn't fit ---------------------------------------------------------------


def test_an_unknown_field_is_e005_with_the_line_and_a_fixed_sentence(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", f"mode: live\nsecret_{CANARY}: 1\n")
    assert only(tmp_path) == Problem(
        CONFIG_FAILURE,
        "bearing.yaml",
        "",
        2,
        "this field is not part of the config file format",
    )


def test_a_bad_value_is_e005_at_its_field_and_line(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", f"mode: live\ndefault_branch: {CANARY}/\n")
    problem = only(tmp_path)
    assert (problem.code, problem.path, problem.field, problem.line) == (
        CONFIG_FAILURE,
        "bearing.yaml",
        "default_branch",
        2,
    )
    assert CANARY not in problem.message


def test_a_missing_required_field_is_e005_at_the_top_of_the_file(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", "default_branch: main\n")
    assert only(tmp_path) == Problem(
        CONFIG_FAILURE, "bearing.yaml", "mode", 1, "a required field is missing"
    )


def test_every_config_file_reports_e005_under_its_own_name(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", "mode: nope\n")
    write(tmp_path, "roles.yaml", ROLES.replace("governance: engineering", "governance: Bad"))
    write(tmp_path, "appetite.yaml", APPETITE.replace("1000000", "50000"))
    found = load_register(tmp_path).problems
    assert [(p.code, p.path, p.field) for p in found] == [
        (CONFIG_FAILURE, "bearing.yaml", "mode"),
        (CONFIG_FAILURE, "roles.yaml", "governance"),
        (CONFIG_FAILURE, "appetite.yaml", "default"),
    ]
    assert [p.line for p in found] == [1, 9, 1]


def test_a_key_the_author_chose_never_appears_in_a_field_path_or_message(tmp_path: Path) -> None:
    bad_key = CANARY.upper()
    text = ROLES.replace("roles:\n", f'roles:\n  {bad_key}:\n    members: ["bob"]\n    x: 1\n')
    write(tmp_path, "roles.yaml", text)
    found = load_register(tmp_path).problems
    assert found
    for problem in found:
        assert CANARY not in repr(problem).lower()
    assert {p.field for p in found} <= {"roles.<key>", ""}
    assert any(p.field == "roles.<key>" for p in found)


def test_a_value_inside_a_keyed_entry_reports_the_key_placeholder(tmp_path: Path) -> None:
    write(tmp_path, "roles.yaml", ROLES.replace("[alice-dev]", '["-bad"]'))
    problem = only(tmp_path)
    assert (problem.code, problem.field, problem.line) == (
        CONFIG_FAILURE,
        "roles.<key>.members[0]",
        3,
    )


def test_a_cross_role_error_points_at_the_field_that_names_the_role(tmp_path: Path) -> None:
    write(tmp_path, "roles.yaml", ROLES.replace("governance: engineering", "governance: ghost"))
    problem = only(tmp_path)
    assert (problem.code, problem.field, problem.line) == (CONFIG_FAILURE, "governance", 9)
    assert problem.message == "a role named here isn't defined under roles"


def test_config_messages_never_repeat_a_value_from_the_file(tmp_path: Path) -> None:
    attempts = {
        "bearing.yaml": [
            f"mode: {CANARY}\n",
            f"mode: live\ndefault_branch: {CANARY}..x\n",
            f"mode: live\ntitle_similarity: {CANARY}\n",
            f'mode: live\nevidence_domains:\n  allow: ["{CANARY}"]\n  action: warn\n',
            f"mode: live\ncategories:\n  add:\n    - id: {CANARY.upper()}\n"
            '      name: "x"\n      covers: "y"\n',
            f"mode: live\ncategories:\n  rename:\n    - id: {CANARY}\n      name: x\n",
        ],
        "roles.yaml": [
            ROLES.replace("alice-dev", CANARY + "_"),
            ROLES.replace("governance: engineering", f"governance: {CANARY}"),
            ROLES.replace("low: [owning-role]", f"low: [{CANARY}]"),
            ROLES.replace("members: [alice-dev]", f'members: [alice-dev]\n    team: "{CANARY}"'),
        ],
        "appetite.yaml": [
            APPETITE.replace("100000", CANARY),
            APPETITE + f"categories:\n  {CANARY}: {{}}\n",
            APPETITE + f"  tolerance: {CANARY * 400}\n",
        ],
    }
    for name, texts in attempts.items():
        for number, text in enumerate(texts):
            root = tmp_path / f"{name}-{number}"
            root.mkdir()
            write(root, name, text)
            found = load_register(root).problems
            assert found, text
            assert all(CANARY not in repr(problem).lower() for problem in found), text
            assert all(problem.path == name for problem in found)


# -- E112: category clashes -------------------------------------------------------------------


@pytest.mark.parametrize(
    "block",
    [
        f'add:\n    - id: {SHIPPED}\n      name: "x"\n      covers: "y"\n',
        'add:\n    - id: mine\n      name: "x"\n      covers: "y"\n'
        '    - id: mine\n      name: "x"\n      covers: "y"\n',
        'rename:\n    - id: no-such-category\n      name: "x"\n',
        f'rename:\n    - id: {SHIPPED}\n      name: "x"\n    - id: {SHIPPED}\n      name: "y"\n',
    ],
)
def test_a_category_clash_is_e112_at_the_categories_key(tmp_path: Path, block: str) -> None:
    write(tmp_path, "bearing.yaml", f"mode: live\ncategories:\n  {block}")
    problem = only(tmp_path)
    assert (problem.code, problem.path, problem.field, problem.line) == (
        CATEGORY_CLASH,
        "bearing.yaml",
        "categories",
        2,
    )
    assert "mine" not in problem.message
    assert load_register(tmp_path).bearing is None


# -- order: the cause before the knock-on errors ----------------------------------------------


def test_an_invalid_bearing_yaml_is_listed_before_the_records_that_fail_because_of_it(
    tmp_path: Path,
) -> None:
    good = (CONFIG / "full" / "bearing.yaml").read_text(encoding="utf-8")
    write(tmp_path, "bearing.yaml", good + "bad_field: 1\n")
    risk_in(tmp_path, NEW)
    result = load_register(tmp_path)
    assert [(p.code, p.path) for p in result.problems] == [
        (CONFIG_FAILURE, "bearing.yaml"),
        (SCHEMA_FAILURE, "risks/R-0001-first.yaml"),
    ]
    assert result.bearing is None


def test_config_problems_come_in_file_order_and_before_every_record_problem(
    tmp_path: Path,
) -> None:
    write(tmp_path, "appetite.yaml", "default: {}\n")
    write(tmp_path, "roles.yaml", "governance: x\n")
    write(tmp_path, "bearing.yaml", "mode: nope\n")
    risk_in(tmp_path, "unknown-category")
    paths = [p.path for p in load_register(tmp_path).problems]
    assert paths[0] == "bearing.yaml"
    assert paths[-1] == "risks/R-0001-first.yaml"
    assert paths.index("roles.yaml") < paths.index("appetite.yaml") < len(paths) - 1


# -- the file layer's refusals and the loader's own codes -------------------------------------


def test_a_symlinked_config_file_is_e004_and_the_rest_still_load(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.yaml"
    secret.write_text(f"mode: {CANARY}\n", encoding="utf-8")
    root = tmp_path / "register"
    root.mkdir()
    (root / "bearing.yaml").symlink_to(secret)
    write(root, "roles.yaml", ROLES)
    result = load_register(root)
    (problem,) = result.problems
    assert (problem.code, problem.path, problem.field) == ("BRG-E004", "bearing.yaml", "")
    assert CANARY not in repr(problem)
    assert result.roles is not None
    assert result.bearing is None


def test_an_oversized_or_non_regular_config_file_is_e004(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", b"x" * (MAX_BYTES + 1))
    os.mkfifo(tmp_path / "appetite.yaml")
    found = load_register(tmp_path).problems
    assert [(p.code, p.path) for p in found] == [
        ("BRG-E004", "bearing.yaml"),
        ("BRG-E004", "appetite.yaml"),
    ]


def test_loader_failures_keep_their_own_codes_for_config_files(tmp_path: Path) -> None:
    write(tmp_path, "bearing.yaml", b"\xff\xfe mode: live\n")
    write(tmp_path, "roles.yaml", "roles: &anchor\n  a: 1\n")
    write(tmp_path, "appetite.yaml", "default:\n\t- x\n")
    found = load_register(tmp_path).problems
    assert [(p.path, p.code) for p in found] == [
        ("bearing.yaml", "BRG-E001"),
        ("roles.yaml", "BRG-E002"),
        ("appetite.yaml", found[2].code),
    ]
    assert found[2].code in ("BRG-E001", "BRG-E002", "BRG-E003")
    assert all(p.line is None or p.line >= 1 for p in found)
    assert all(CANARY not in repr(p) for p in found)
