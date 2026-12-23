"""The pure checks behind `brg new`'s issue and finding paths, and the prompt layer's `check`:
dates, the scanner ID, the link shape, the closest-risk ranking and its choice line, the summary
line, and that the link checks give the same verdict as `brg lint` for the same link."""

from datetime import date
from pathlib import Path

import pytest
from _canary import TOKEN, never_shown
from _new_setup import CONFIG, TODAY
from _records import CANARY

from bearing_register.commands.linking import refuse_text_links, refuse_ticket
from bearing_register.core import triage
from bearing_register.core.ids import RecordId
from bearing_register.core.triage import RiskChoice
from bearing_register.errors import TooManyAttemptsError
from bearing_register.lint.rules_links import LINK_FLAGS, link_codes, text_link_codes
from bearing_register.lint.runner import lint
from bearing_register.prompts import ScriptedPrompter

# -- dates ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-20", date(2026, 12, 20)),
        ("2024-02-29", date(2024, 2, 29)),
        ("0001-01-01", date(1, 1, 1)),
        ("2026-12-2", None),
        ("2026-1-20", None),
        ("2026-12-20 ", None),
        (" 2026-12-20", None),
        ("2025-02-29", None),
        ("2026-00-10", None),
        ("2026-12-32", None),
        ("2026\u201112\u201120", None),  # non-breaking hyphens
        ("\u0662\u0660\u0662\u0666-12-20", None),  # Arabic-Indic digits
        ("", None),
    ],
)
def test_parse_date_takes_only_a_real_iso_date(text: str, expected: date | None) -> None:
    assert triage.parse_date(text) == expected


def test_an_event_date_may_be_today_or_earlier_and_a_fix_by_today_or_later() -> None:
    assert triage.refuse_event_date("2026-12-20", TODAY) is None
    assert triage.refuse_event_date("2026-12-19", TODAY) is None
    assert triage.refuse_event_date("2026-12-21", TODAY) == triage.AFTER_TODAY
    assert triage.refuse_event_date("tomorrow", TODAY) == triage.NOT_A_DATE
    assert triage.refuse_fix_by("2026-12-20", TODAY) is None
    assert triage.refuse_fix_by("2026-12-21", TODAY) is None
    assert triage.refuse_fix_by("2026-12-19", TODAY) == triage.BEFORE_TODAY
    assert triage.refuse_fix_by("soon", TODAY) == triage.NOT_A_DATE


# -- the scanner's ID, the link shape ------------------------------------------------------------


@pytest.mark.parametrize("text", ["A", "SC-1042", "a.b_c-d:e#f", "7", "x" * 100])
def test_a_scanner_id_of_the_allowed_characters_is_accepted(text: str) -> None:
    assert triage.refuse_scanner_id(text) is None


@pytest.mark.parametrize(
    "text", ["", "x" * 101, "a b", "a/b", "a\\b", "a\u00e9", "a\n", "a;b", "a*"]
)
def test_a_scanner_id_outside_them_is_refused(text: str) -> None:
    assert triage.refuse_scanner_id(text) == triage.NOT_A_SCANNER_ID


def test_the_link_shape_is_no_white_space_and_at_most_2048_characters() -> None:
    assert triage.refuse_link_shape("https://example.org/" + "x" * 2028) is None
    assert triage.refuse_link_shape("https://example.org/" + "x" * 2029) == triage.NOT_A_LINK
    assert triage.refuse_link_shape("https://example.org/a b") == triage.NOT_A_LINK
    assert triage.refuse_link_shape("https://example.org/a\tb") == triage.NOT_A_LINK


# -- the closest risks ---------------------------------------------------------------------------


def choice(number: int, title: str, level: str | None = "low") -> RiskChoice:
    return RiskChoice(RecordId("R", number), title, level, level)


def test_the_closest_titles_come_first_and_a_tie_goes_to_the_lower_number() -> None:
    risks = [
        choice(9, "Unrelated thing"),
        choice(10000, "Backups fail silently"),
        choice(2, "Backups fail silently"),
        choice(5, "Backups fail"),
    ]
    ranked = triage.rank_matches("Backups fail silently", risks, limit=4)
    assert [str(risk.id) for risk in ranked] == ["R-0002", "R-10000", "R-0005", "R-0009"]


def test_the_ranking_is_cut_at_three_by_default_and_lists_a_risk_with_nothing_in_common() -> None:
    risks = [choice(number, "qqqq") for number in (4, 3, 2, 1)]
    ranked = triage.rank_matches("zzzz", risks)
    assert [str(risk.id) for risk in ranked] == ["R-0001", "R-0002", "R-0003"]
    assert triage.MATCH_LIMIT == 3
    assert triage.rank_matches("anything", []) == []


def test_the_ranking_ignores_case_and_width() -> None:
    ranked = triage.rank_matches("BACKUPS FAIL", [choice(2, "Other"), choice(1, "backups fail")])
    assert str(ranked[0].id) == "R-0001"


def test_a_choice_line_shows_the_id_the_title_and_the_levels() -> None:
    line = triage.match_line(choice(3, "Attacker signs in", "very_low"))
    assert line == "R-0003 · Attacker signs in · likelihood very low, impact very low"


def test_a_choice_line_without_levels_says_tier_unquantified() -> None:
    assert triage.match_line(choice(3, "A title", None)) == "R-0003 · A title · tier unquantified"


def test_a_long_title_is_shortened_to_sixty_characters() -> None:
    line = triage.match_line(choice(1, "t" * 100))
    assert "t" * 60 + "…" in line
    assert "t" * 61 not in line


@pytest.mark.parametrize("bad", ["a\u202eb", "a\x1bb", "a\u200bb", "a\u2028b"])
def test_a_title_with_a_character_the_terminal_would_act_on_is_left_out(bad: str) -> None:
    assert triage.match_line(choice(1, bad)) == "R-0001 · likelihood low, impact low"


@pytest.mark.parametrize(
    ("status", "steps", "expected"),
    [
        ("actionable", 1, "root cause actionable, 1 step"),
        ("step_limit", 5, "root cause step limit, 5 steps"),
        ("follow_up", 0, "root cause follow up, 0 steps"),
    ],
)
def test_the_root_cause_summary(status: str, steps: int, expected: str) -> None:
    assert triage.root_cause_summary(status, steps) == expected


# -- the same verdict as lint --------------------------------------------------------------------

LINKS = [
    "https://example.org/report",
    "https://example.org:443/report",
    "https://sub.example.org/a?b=c#d",
    "http://example.org/x",
    "HTTPS://example.org/x",
    "https://user@example.org/x",
    "https://user:secret@example.org/x",
    "https://bit.ly/abc",
    "https://sub.bit.ly/abc",
    "https://127.0.0.1/x",
    "https://2130706433/x",
    "https://0x7f000001/x",
    "https://[::1]/x",
    "https://EXAMPLE.org/x",
    "https://example.org./x",
    "https://exa%6dple.org/x",
    "https://example.org:99999/x",
    "https://example.org:0/x",
    "https:///x",
    "https://\u00df.example/x",
    "https://" + "".join(map(chr, (0x43F, 0x440, 0x438, 0x43C, 0x435, 0x440))) + ".com/x",
    f"https://{chr(0x430)}pple.com/x",
    "javascript:alert(1)",
    "example.org/ticket",
    "file:///etc/passwd",
    "https://exa\\mple.org/x",
]


def lint_errors_and_link_warnings(folder: Path, field: str, value: str) -> tuple[int, int]:
    for name, text in CONFIG.items():
        (folder / name).write_text(text, encoding="utf-8")
    (folder / "issues").mkdir(exist_ok=True)
    extra = f'ticket_url: "{value}"\n' if field == "ticket_url" else ""
    what = f'"See {value}"' if field == "what_happened" else "x"
    (folder / "issues" / "I-0001-a.yaml").write_text(
        "id: I-0001\nstatus: open\ntitle: A\n"
        f"what_happened: {what}\noccurred_on: 2026-12-01\nowner: security\ncreated: 2026-12-01\n"
        f'no_risk_reason: "None applies."\n{extra}',
        encoding="utf-8",
    )
    result = lint(folder)
    # Only the link warnings: `user@host` also reads as an e-mail address (W420), which is not
    # about the link.
    link_warnings = [f for f in result.findings if f.code in ("BRG-W406", "BRG-W407")]
    return result.errors, len(link_warnings)


@pytest.mark.parametrize("link", LINKS)
def test_the_ticket_check_gives_lints_verdict_for_a_ticket_url(link: str, tmp_path: Path) -> None:
    errors, warnings = lint_errors_and_link_warnings(tmp_path, "ticket_url", link)
    assert (refuse_ticket(link) is not None) == (errors > 0), link
    codes = link_codes(link)
    assert sum(code.startswith("BRG-W") for code in codes) == warnings, link


@pytest.mark.parametrize("link", LINKS)
def test_the_text_check_gives_lints_verdict_for_a_link_inside_text(
    link: str, tmp_path: Path
) -> None:
    errors, warnings = lint_errors_and_link_warnings(tmp_path, "what_happened", link)
    text = f"See {link}"
    if "://" not in link:
        # lint finds only `scheme://` links in text, so a bare host or `javascript:` passes there.
        assert text_link_codes(text) == ()
        assert refuse_text_links(text) is None
        return
    assert (refuse_text_links(text) is not None) == (errors > 0), link
    assert sum(code.startswith("BRG-W") for code in text_link_codes(text)) == warnings, link


def test_the_table_the_rules_and_the_prompt_share_has_every_link_rule() -> None:
    assert sorted(LINK_FLAGS) == [
        "BRG-E400", "BRG-E401", "BRG-E402", "BRG-E403", "BRG-E404", "BRG-W406", "BRG-W407",
    ]  # fmt: skip


# -- the prompt layer's check ---------------------------------------------------------------------


def test_a_refused_answer_is_asked_again_and_counts_toward_three(
    capsys: pytest.CaptureFixture[str],
) -> None:
    bad = f"-{TOKEN}"
    prompter = ScriptedPrompter([bad, bad, "fine"])
    given = prompter.text("Q", check=lambda text: None if text == "fine" else "Not that.")
    assert given == "fine"
    captured = capsys.readouterr()
    assert captured.err.count("Not that.") == 2
    never_shown(bad, captured.out, captured.err)
    third = ScriptedPrompter([bad, bad, bad, "fine"])
    with pytest.raises(TooManyAttemptsError):
        third.text("Q", check=lambda text: "Not that.")


def test_the_check_does_not_see_an_empty_optional_answer_or_one_over_the_limit() -> None:
    seen: list[str] = []

    def check(text: str) -> str | None:
        seen.append(text)
        return None

    assert ScriptedPrompter([""]).text("Q", required=False, check=check) == ""
    ScriptedPrompter(["x" * 6, "ok"]).text("Q", max_length=5, check=check)
    assert seen == ["ok"]


def test_a_refusal_that_repeats_nothing_keeps_the_canary_out(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ScriptedPrompter([CANARY, "ok"]).text(
        "Q", check=lambda text: "Not that." if CANARY in text else None
    )
    captured = capsys.readouterr()
    never_shown(CANARY, captured.out, captured.err)
