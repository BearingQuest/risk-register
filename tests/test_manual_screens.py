"""R116: what `brg` prints, as the manual quotes it, still exists in the package, and the status
diagram draws the moves `core/lifecycle.py` allows. The words beside a diagram aren't checked."""

from pathlib import Path

import pytest
from _manual_checks import (
    MIN_FRAGMENT,
    UNCHECKED_BLOCKS,
    diagram_edges,
    diagram_problems,
    fragments,
    risk_edges,
    screen_problems,
    string_constants,
)

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "docs" / "manual"
HAYSTACK = string_constants()


def manual_texts() -> dict[str, str]:
    return {
        str(page.relative_to(MANUAL)): page.read_text(encoding="utf-8")
        for page in sorted(MANUAL.rglob("*.md"))
    }


def test_every_fragment_of_screen_text_is_in_the_package() -> None:
    assert screen_problems(manual_texts(), HAYSTACK) == []


def test_the_status_diagram_draws_the_moves_a_risk_may_make() -> None:
    page = (MANUAL / "how-to" / "move-a-record-forward.md").read_text(encoding="utf-8")
    assert diagram_problems(page) == []


def test_every_unchecked_block_names_a_page_and_a_reason() -> None:
    for block, reason in UNCHECKED_BLOCKS.items():
        assert "#" in block and reason.strip()


def test_the_risk_moves_are_the_ones_the_plan_drew() -> None:
    assert risk_edges() == {
        ("identified", "assessing"),
        ("assessing", "active"),
        ("active", "accepted"),
        ("active", "monitored"),
        ("accepted", "active"),
        ("monitored", "active"),
        *(
            (a, b)
            for a in ("identified", "assessing", "active", "accepted", "monitored")
            for b in ("closed", "superseded")
        ),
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


def test_a_fragment_leaves_out_what_was_typed_a_placeholder_and_a_menu_number() -> None:
    assert fragments("Enter a number: » 1") == ["Enter a number"]
    assert fragments("  2. Another risk, by ID") == ["Another risk, by ID"]
    assert fragments("Created <risks/R-0001-stolen-password.yaml>") == []
    assert fragments("1/5 Title: what could go wrong, in a few words: » Stolen password") == [
        "1/5 Title",
        "what could go wrong, in a few words",
    ]
    assert all(len(part) >= MIN_FRAGMENT for part in fragments("Wrote: risks/ and more things"))


def test_text_that_is_not_in_the_package_is_noticed() -> None:
    page = "```text\nWhat are you adding?\nA sentence brgzq9 never printed\n```\n"
    found = screen_problems({"p.md": page}, "What are you adding?\x00other", {})
    assert found == ["p.md:3: not in the package: A sentence brgzq9 never printed"]


def test_a_fragment_cannot_match_across_two_constants() -> None:
    page = "```text\nfirst half second half\n```\n"
    assert screen_problems({"p.md": page}, "first half\x00second half", {}) != []


def test_a_block_with_nothing_long_enough_to_check_fails_unless_named() -> None:
    page = "intro\n\n```text\n<path>\n  1. ok\n```\n\n```console\n$ brg init\n```\n"
    assert screen_problems({"p.md": page}, "", {}) == [
        "p.md#1 has no fragment long enough to check"
    ]
    assert screen_problems({"p.md": page}, "", {"p.md#1": "only a placeholder"}) == []


def test_an_unchecked_block_with_no_reason_fails() -> None:
    page = "```text\n<path>\n```\n"
    assert screen_problems({"p.md": page}, "", {"p.md#1": ""}) == [
        "p.md#1 is unchecked with no reason"
    ]


def test_blocks_other_than_text_are_not_screen_text() -> None:
    page = "```console\n$ brg init and many words that are not printed\n```\n"
    assert screen_problems({"p.md": page}, "", {}) == []


def test_docstrings_are_not_screen_text(tmp_path: Path) -> None:
    (tmp_path / "m.py").write_text(
        '"""Module words here."""\n\n\ndef f() -> str:\n    """Function words here."""\n'
        '    return f"Printed words {1} here"\n',
        encoding="utf-8",
    )
    constants = string_constants(tmp_path)
    assert "Printed words " in constants
    assert "Module words" not in constants and "Function words" not in constants


@pytest.mark.parametrize("needle", ["What are you adding?", "Enter a number", "Renumbered "])
def test_the_package_holds_the_prompts_the_manual_quotes(needle: str) -> None:
    assert needle in HAYSTACK
