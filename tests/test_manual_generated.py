"""R114: the command and lint-rule reference pages are generated from the code, and a test fails
when either is out of date, the way tests/test_fieldref.py does for docs/fields.md."""

import re
from pathlib import Path

import pytest
from _manual_checks import leaf_commands
from manualgen import __main__ as manualgen_main
from manualgen import commands, paths, rules
from manualgen.text import cell, escape, paragraphs

from bearing_register.lint.registry import RULES

ROOT = Path(__file__).resolve().parent.parent


def test_commands_md_is_up_to_date() -> None:
    assert paths.COMMANDS_MD.read_text(encoding="utf-8") == commands.render(), "run `make manual`"


def test_lint_rules_md_is_up_to_date() -> None:
    assert paths.RULES_MD.read_text(encoding="utf-8") == rules.render(), "run `make manual`"


def test_a_stale_page_would_be_noticed() -> None:
    stale = paths.RULES_MD.read_text(encoding="utf-8").replace("### BRG-E104", "### BRG-E999", 1)
    assert stale != rules.render()
    stale = paths.COMMANDS_MD.read_text(encoding="utf-8").replace("`--root`", "`--folder`", 1)
    assert stale != commands.render()


def test_the_output_does_not_depend_on_terminal_width_colour_or_platform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = (commands.render(), rules.render())
    for name, value in (
        ("COLUMNS", "20"),
        ("NO_COLOR", "1"),
        ("FORCE_COLOR", "1"),
        ("TERM", "dumb"),
    ):
        monkeypatch.setenv(name, value)
    assert (commands.render(), rules.render()) == before


def test_the_pages_use_unix_line_endings_and_end_with_one_newline() -> None:
    for page in (paths.COMMANDS_MD, paths.RULES_MD):
        data = page.read_bytes()
        assert b"\r" not in data
        assert data.endswith(b"\n") and not data.endswith(b"\n\n")


def test_every_command_and_every_option_is_on_the_commands_page() -> None:
    page = commands.render()
    for path, command in leaf_commands().items():
        assert f"## brg {' '.join(path)}\n" in page
        for param in command.params:
            assert f"`{param.opts[0]}`" in page or f"`{param.name.upper()}`" in page


def test_every_rule_has_a_heading_of_its_code_with_its_texts() -> None:
    page = rules.render()
    for code, rule in RULES.items():
        assert f"\n### {code}\n" in page
        assert rule.fix.replace("<", "&lt;") in page or rule.fix in page
        for variant in rule.variants.values():
            assert variant.fix is None or variant.fix in page
    assert page.index("## Errors") < page.index("## Warnings")
    errors = page[: page.index("## Warnings")]
    assert all(f"### {code}\n" in errors for code, r in RULES.items() if r.severity == "error")


def test_the_option_defaults_are_shown() -> None:
    page = commands.render()
    assert "| `--require-baseline` | no value | off |" in page
    assert "| `--root` | path | none |" in page


def test_the_generated_text_has_no_html_outside_a_code_span() -> None:
    for page in (commands.render(), rules.render()):
        outside = re.sub(r"`[^`]*`", "", page)
        assert not re.search(r"<[A-Za-z/]", outside)


def test_text_helpers_escape_markup_but_not_code() -> None:
    assert escape("a <b> and `<c>` and *d*") == "a &lt;b> and `<c>` and \\*d\\*"
    assert cell("a | b\nc") == "a \\| b c"
    assert paragraphs("One\nline.\n\n  Two.  \n") == ["One line.", "Two."]


def test_main_writes_both_pages_and_check_reports_a_stale_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(paths, "COMMANDS_MD", tmp_path / "reference" / "commands.md")
    monkeypatch.setattr(paths, "RULES_MD", tmp_path / "reference" / "lint-rules.md")
    assert manualgen_main.main(["--check"]) == 1
    assert "commands.md is out of date" in capsys.readouterr().err
    assert manualgen_main.main([]) == 0
    assert manualgen_main.main(["--check"]) == 0
    paths.RULES_MD.write_text("old\n", encoding="utf-8")
    assert manualgen_main.main(["--check"]) == 1
    assert manualgen_main.main(["--nope"]) == 2


def test_the_makefile_has_a_manual_target_that_regenerates_the_pages() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    index = next(i for i, line in enumerate(makefile) if line.startswith("manual:"))
    assert "## " in makefile[index]
    assert makefile[index + 1] == "\tPYTHONPATH=tests uv run python -m manualgen"
    assert ".PHONY: manual" in makefile
