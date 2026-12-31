"""R113, R116: every `brg` command has a how-to page that shows it, and every command and option
shown in a code block of the manual exists in the Typer app."""

from pathlib import Path

import pytest
from _manual_checks import (
    COMMAND_PAGES,
    coverage_problems,
    group_paths,
    leaf_commands,
    option_names,
    shown_problems,
    shows_command,
)

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual"
HOW_TO = MANUAL / "how-to"

COMMANDS = leaf_commands()


def manual_texts() -> dict[str, str]:
    return {
        str(page.relative_to(ROOT)): page.read_text(encoding="utf-8")
        for page in sorted(MANUAL.rglob("*.md"))
    }


def test_the_app_has_the_seven_commands_the_plan_knew() -> None:
    assert sorted(COMMANDS) == [
        ("edit",),
        ("evidence", "hash"),
        ("explain",),
        ("init",),
        ("lint",),
        ("new",),
        ("renumber",),
    ]


def test_every_command_is_shown_on_its_how_to_page() -> None:
    assert coverage_problems(COMMANDS, COMMAND_PAGES, HOW_TO) == []


def test_every_command_and_option_in_the_manuals_code_blocks_exists() -> None:
    assert shown_problems(COMMANDS, manual_texts()) == []


def test_a_command_with_no_page_is_noticed() -> None:
    pages = {path: name for path, name in COMMAND_PAGES.items() if path != ("evidence", "hash")}
    assert coverage_problems(COMMANDS, pages, HOW_TO) == ["brg evidence hash is on no how-to page"]


def test_a_page_for_a_command_that_is_gone_is_noticed() -> None:
    pages = {**COMMAND_PAGES, ("gone",): "x.md"}
    found = coverage_problems(COMMANDS, pages, HOW_TO)
    assert found == ["x.md is listed for brg gone, which isn't a command"]


def test_a_missing_page_and_a_page_that_does_not_show_its_command_are_noticed(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.md").write_text("brg init in prose, and `$ brg init` inline\n", encoding="utf-8")
    pages = {("init",): "a.md", ("new",): "b.md"}
    found = coverage_problems({("init",): None, ("new",): None}, pages, tmp_path)
    assert found == ["a.md has no `$ brg init` line in a code block", "b.md doesn't exist"]


@pytest.mark.parametrize(
    ("block", "path", "expected"),
    [
        ("```console\n$ brg init\n```\n", ("init",), True),
        ("```console\n$ uv run brg init --root x\n```\n", ("init",), True),
        ("```console\n$ uv run --project ../r brg lint\n```\n", ("lint",), True),
        ("```console\n$ brg evidence hash file.pdf\n```\n", ("evidence", "hash"), True),
        ("```console\n$ brg initial\n```\n", ("init",), False),
        ("```console\n$ brg evidence\n```\n", ("evidence", "hash"), False),
        ("$ brg init\n", ("init",), False),
    ],
)
def test_shows_command_reads_dollar_lines_in_code_blocks(
    block: str, path: tuple[str, ...], expected: bool
) -> None:
    assert shows_command(block, path) is expected


def shown(text: str) -> list[str]:
    return shown_problems(COMMANDS, {"page.md": text})


def test_a_real_command_and_option_pass() -> None:
    text = (
        "```console\n$ brg lint --require-baseline --root . && git add -A\n$ brg --version\n```\n"
    )
    assert shown(text) == []


def test_an_option_the_command_does_not_have_is_noticed() -> None:
    found = shown("```console\n$ brg lint --no-such-option\n```\n")
    assert found == ["page.md:2: `brg lint` has no option --no-such-option"]


def test_an_option_of_another_command_is_noticed() -> None:
    found = shown("```console\n$ brg explain --require-baseline\n```\n")
    assert found == ["page.md:2: `brg explain` has no option --require-baseline"]


def test_a_command_that_does_not_exist_is_noticed_on_a_dollar_line() -> None:
    assert shown("```console\n$ brg verify\n```\n") == ["page.md:2: `brg verify` is not a command"]
    assert shown("```console\n$ brg evidence\n```\n") == [
        "page.md:2: `brg evidence` needs a subcommand"
    ]


def test_a_second_command_after_an_and_is_checked() -> None:
    assert shown("```console\n$ git add -A && brg nothing\n```\n") == [
        "page.md:2: `brg nothing` is not a command"
    ]


def test_screen_text_is_checked_only_where_brg_names_a_real_command() -> None:
    text = (
        "```text\n"
        "Next: run brg lint --require-baseline, then commit it.\n"
        "brg did not commit or push anything.\n"
        "brg lint --gone\n"
        "```\n"
    )
    assert shown(text) == ["page.md:4: `brg lint` has no option --gone"]


def test_diagram_labels_are_checked_like_screen_text() -> None:
    text = '```mermaid\nflowchart LR\n    a["brg new, brg edit or brg renumber --nope"]\n```\n'
    assert shown(text) == ["page.md:3: `brg renumber` has no option --nope"]


def test_prose_and_placeholders_are_left_alone() -> None:
    text = "Run brg nothing in prose.\n\n```console\n$ brg edit <ID> --root <folder>\n```\n"
    assert shown(text) == []


def test_option_names_and_groups_come_from_the_app() -> None:
    assert {"--root", "--default-branch", "--require-baseline", "--help"} <= option_names(
        COMMANDS[("lint",)]
    )
    assert group_paths(COMMANDS) == {("evidence",)}
