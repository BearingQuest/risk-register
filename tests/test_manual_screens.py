"""R116: what `brg` prints, as the manual shows it, is text the package can print, and the status
diagram draws the moves `core/lifecycle.py` allows. The words beside a diagram aren't checked.

The screen check works from the code's side (see `tests/_manual_checks.py`): every `text` block of
the manual shows real output, and a line passes only when a constant or an f-string in the package
accounts for it. Each test of the checker below uses a small package of its own."""

import re
from pathlib import Path

import pytest
from _manual_checks import (
    MIN_LITERAL,
    UNCHECKED_BLOCKS,
    accounted,
    checked_spans,
    diagram_edges,
    diagram_problems,
    risk_edges,
    screen_lines,
    screen_problems,
)
from _markdown import fences

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual"
KNOWN = accounted()


def manual_texts() -> dict[str, str]:
    return {
        str(page.relative_to(MANUAL)): page.read_text(encoding="utf-8")
        for page in sorted(MANUAL.rglob("*.md"))
    }


def test_every_line_of_screen_text_is_accounted_for_by_the_package() -> None:
    assert screen_problems(manual_texts(), KNOWN) == []


def test_no_text_block_is_left_unchecked() -> None:
    assert UNCHECKED_BLOCKS == {}


def screen_samples() -> list[tuple[str, int, str]]:
    return [
        (name, at, line)
        for name, text in manual_texts().items()
        for block in fences(text)
        if block.info == "text"
        for at, line in screen_lines(block)
    ]


def test_changing_one_word_of_a_checked_line_makes_it_fail() -> None:
    """For every line of every `text` block, and every word of the text the package fixes."""
    tried = 0
    pages_tried = set()
    for name, at, line in screen_samples():
        spans = checked_spans(line, KNOWN)
        assert spans is not None, f"{name}:{at}"
        for start, end in spans:
            for word in re.finditer(r"[A-Za-z]+", line[start:end]):
                first, last = start + word.start(), start + word.end()
                changed = f"{line[:first]}zzqx{line[last:]}"
                assert checked_spans(changed, KNOWN) is None, f"{name}:{at}: {word.group()}"
                tried += 1
                pages_tried.add(name)
    assert tried > 500
    assert {f"how-to/{page}.md" for page in ("add-a-record", "check-the-register")} <= pages_tried
    assert pages_tried >= {
        f"how-to/{page}.md"
        for page in (
            "set-up-a-register",
            "add-a-record",
            "move-a-record-forward",
            "check-the-register",
            "fix-an-id-clash",
            "record-evidence",
        )
    }


def test_a_line_shown_as_real_output_has_no_angle_brackets_around_it() -> None:
    for name, at, line in screen_samples():
        assert not re.search(r"<[^>]*>", line), f"{name}:{at}"


def test_the_status_diagram_draws_the_moves_a_risk_may_make() -> None:
    page = (MANUAL / "how-to" / "move-a-record-forward.md").read_text(encoding="utf-8")
    assert diagram_problems(page) == []


def test_every_unchecked_block_names_a_page_and_a_reason() -> None:
    for block, reason in UNCHECKED_BLOCKS.items():
        assert "#" in block and reason.strip()


def test_the_risk_moves_are_the_ones_the_plan_drew() -> None:
    open_statuses = ("identified", "assessing", "active", "accepted", "monitored")
    assert risk_edges() == {
        ("identified", "assessing"),
        ("assessing", "active"),
        ("active", "accepted"),
        ("active", "monitored"),
        ("accepted", "active"),
        ("monitored", "active"),
        *((a, b) for a in open_statuses for b in ("closed", "superseded")),
    }


DIAGRAM = """```mermaid
flowchart LR
    identified --> assessing
    assessing --> active
    active --> accepted
    active --> monitored
    accepted --> active
    monitored --> active
    any["identified, assessing, active, accepted or monitored"] --> closed
    any --> superseded
```
"""


def test_a_correct_diagram_has_no_problem() -> None:
    assert diagram_problems(DIAGRAM) == []
    assert ("monitored", "closed") in diagram_edges(DIAGRAM)


def test_an_edge_that_is_not_allowed_or_is_missing_is_noticed() -> None:
    skipped = DIAGRAM.replace("assessing --> active", "assessing --> accepted")
    found = diagram_problems(skipped)
    assert "drawn but not allowed: assessing to accepted" in found
    assert "allowed but not drawn: assessing to active" in found


def test_a_dropped_move_back_is_noticed() -> None:
    found = diagram_problems(DIAGRAM.replace("    monitored --> active\n", ""))
    assert found == ["allowed but not drawn: monitored to active"]


@pytest.fixture
def tiny(tmp_path: Path) -> tuple[frozenset[str], tuple[re.Pattern[str], ...]]:
    """A package that prints one prompt, one line with a hole and one with a `{field}`."""
    (tmp_path / "m.py").write_text(
        '"""Docstring words are not printed."""\n\n\n'
        "def f(name: str, n: int) -> None:\n"
        '    ask("What are you adding?")\n'
        '    echo(f"  Created {name} just now")\n'
        '    say("The reference at {field} names a record")\n'
        '    echo(f"{n} {name}")\n',
        encoding="utf-8",
    )
    return accounted(tmp_path)


def page(*lines: str) -> dict[str, str]:
    return {"p.md": "```text\n" + "\n".join(lines) + "\n```\n"}


def test_a_constant_an_f_string_and_a_format_hole_account_for_a_line(tiny) -> None:  # type: ignore[no-untyped-def]
    lines = (
        "What are you adding?",
        "Created risks/R-0001-x.yaml just now",
        "The reference at `risks[0]` names a record",
    )
    assert screen_problems(page(*lines), tiny, {}) == []


def test_one_changed_word_is_noticed(tiny) -> None:  # type: ignore[no-untyped-def]
    found = screen_problems(page("What are you removing?", "Created x in a while"), tiny, {})
    assert [problem.split(": not in")[0] for problem in found] == ["p.md:2", "p.md:3"]


def test_a_pattern_with_too_little_fixed_text_accounts_for_nothing(tiny) -> None:  # type: ignore[no-untyped-def]
    assert MIN_LITERAL == 8
    assert screen_problems(page("3 anything at all"), tiny, {}) != []


def test_docstrings_are_not_screen_text(tiny) -> None:  # type: ignore[no-untyped-def]
    assert screen_problems(page("Docstring words are not printed."), tiny, {}) != []


def test_what_was_typed_and_the_joins_are_not_checked(tiny) -> None:  # type: ignore[no-untyped-def]
    lines = (
        "What are you adding?: » anything the person typed",
        "1. What are you adding?",
        "brg init: What are you adding?",
        "error BRG-E111 risks/R-0001-x.yaml:9: The reference at `x` names a record",
        "  Fix: What are you adding?",
        "What are you adding? (y/n): » y",
    )
    assert screen_problems(page(*lines), tiny, {}) == []


def test_a_line_that_only_stands_for_omitted_lines_is_skipped(tiny) -> None:  # type: ignore[no-untyped-def]
    assert screen_problems(page("What are you adding?", "  <the other roles>"), tiny, {}) == []


def test_a_block_with_nothing_to_check_fails_unless_named(tiny) -> None:  # type: ignore[no-untyped-def]
    omitted = {"p.md": "```text\n<the other roles>\n```\n```console\n$ brg init\n```\n"}
    assert screen_problems(omitted, tiny, {}) == ["p.md#1 has nothing to check"]
    assert screen_problems(omitted, tiny, {"p.md#1": "only an omission"}) == []


def test_an_unchecked_block_with_no_reason_fails(tiny) -> None:  # type: ignore[no-untyped-def]
    assert screen_problems(page("What are you adding?"), tiny, {"p.md#2": ""}) == [
        "p.md#2 is unchecked with no reason"
    ]


def test_blocks_other_than_text_are_not_screen_text(tiny) -> None:  # type: ignore[no-untyped-def]
    other = {"p.md": "```console\n$ brg init and words that are not printed\n```\n"}
    assert screen_problems(other, tiny, {}) == []


@pytest.mark.parametrize("needle", ["What are you adding?", "Enter a number", "Renumbered "])
def test_the_package_holds_the_prompts_the_manual_quotes(needle: str) -> None:
    assert needle in KNOWN[0] or any(needle in text for text in KNOWN[0])
