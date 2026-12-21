"""The root-cause chain's rules (R21 to R24): the prompt texts, the echo, the endings."""

import pytest
from _records import fixture_text, reload

from bearing_register.core import rootcause
from bearing_register.core.ids import RecordType
from bearing_register.prompts import SHORT_ANSWER
from bearing_register.schema.common import MAX_TEXT
from bearing_register.schema.finding import Finding
from bearing_register.schema.issue import Issue, RootCause, RootCauseStatus
from bearing_register.yamlio.emitter import emit

ISSUE = (
    b"id: I-0001\nstatus: open\ntitle: Backup failed\nwhat_happened: Checksum error.\n"
    b"occurred_on: 2026-11-28\nowner: it-operations\ncreated: 2026-12-02\n"
    b"no_risk_reason: Recorded.\n"
)
FLAG = "\U0001f1e9\U0001f1ea"  # two regional indicators: one flag


def test_the_status_words_are_the_schemas() -> None:
    assert {rootcause.ACTIONABLE, rootcause.STEP_LIMIT, rootcause.FOLLOW_UP} == {
        status.value for status in RootCauseStatus
    }


def test_a_cause_the_prompt_accepts_fits_the_schema() -> None:
    assert SHORT_ANSWER <= MAX_TEXT


@pytest.mark.parametrize("step", range(1, 6))
def test_the_header(step: int) -> None:
    assert rootcause.header(step) == f"Step {step} of up to 5"


@pytest.mark.parametrize("step", [0, 6, -1])
def test_a_step_outside_one_to_five_is_refused(step: int) -> None:
    with pytest.raises(ValueError, match="outside 1 to 5"):
        rootcause.header(step)
    with pytest.raises(ValueError, match="outside 1 to 5"):
        rootcause.prompt(step, "a")


def test_the_first_prompt() -> None:
    assert rootcause.prompt(1, None) == "Step 1 of up to 5: What caused this?"


def test_a_later_prompt_shows_the_last_answer_in_double_quotes() -> None:
    assert rootcause.prompt(2, "No one checked") == (
        'Step 2 of up to 5: You said: "No one checked". What led to that?'
    )
    assert rootcause.prompt(5, "x") == 'Step 5 of up to 5: You said: "x". What led to that?'


def test_the_first_step_takes_no_earlier_answer_and_a_later_one_needs_it() -> None:
    with pytest.raises(ValueError, match="no earlier answer"):
        rootcause.prompt(1, "a")
    with pytest.raises(ValueError, match="needs the earlier answer"):
        rootcause.prompt(2, None)


def test_a_long_answer_is_shortened_in_the_prompt_only() -> None:
    answer = "a" * 61
    assert rootcause.prompt(2, answer) == (
        f'Step 2 of up to 5: You said: "{"a" * 60}…". What led to that?'
    )


@pytest.mark.parametrize("answer", ["", "a", "a" * 59, "a" * 60])
def test_an_answer_that_fits_is_shown_whole(answer: str) -> None:
    assert rootcause.shorten(answer) == answer


def test_one_over_the_limit_is_cut_with_an_ellipsis() -> None:
    assert rootcause.shorten("a" * 61) == "a" * 60 + "…"


def test_the_cut_drops_spaces_before_the_ellipsis() -> None:
    assert rootcause.shorten("a" * 58 + "   bbb") == "a" * 58 + "…"


def test_the_cut_never_lands_inside_a_combining_sequence() -> None:
    acute = "́"
    text = "a" * 59 + "e" + acute * 3 + "z"
    assert rootcause.shorten(text) == "a" * 59 + "…"
    assert rootcause.shorten("a" * 60 + acute) == "a" * 59 + "…"


@pytest.mark.parametrize("extra", ["️", "\U0001f3fd"])
def test_the_cut_never_separates_a_variation_selector_or_skin_tone_from_its_base(
    extra: str,
) -> None:
    text = "a" * 59 + "☝" + extra + "tail"
    assert rootcause.shorten(text) == "a" * 59 + "…"


def test_the_cut_never_splits_a_flag() -> None:
    assert rootcause.shorten("a" * 59 + FLAG + "z") == "a" * 59 + "…"
    assert rootcause.shorten("a" * 58 + FLAG + FLAG + "z") == "a" * 58 + FLAG + "…"


def test_an_answer_of_only_combining_marks_gives_just_the_ellipsis() -> None:
    assert rootcause.shorten("́" * 61) == "…"


def test_follows_up_is_a_lone_question_mark_only() -> None:
    assert rootcause.follows_up("?")
    for other in ["", "??", "? ", "not sure?", "\uff1f", "y"]:
        assert not rootcause.follows_up(other)


@pytest.mark.parametrize(
    ("step", "status"), [(1, None), (2, None), (3, None), (4, None), (5, "step_limit")]
)
def test_only_the_last_step_ends_without_the_question(step: int, status: str | None) -> None:
    assert rootcause.status_after_answer(step) == status


def test_a_yes_ends_as_actionable_and_a_no_goes_on() -> None:
    assert rootcause.status_after_confirm(True) == "actionable"
    assert rootcause.status_after_confirm(False) is None


# -- what a chain that ends at the first step writes ----------------------------------------------


def test_a_chain_with_no_causes_and_follow_up_loads_back_and_has_no_gate_against_it() -> None:
    issue = reload(Issue, ISSUE).model_copy(
        update={"root_cause": RootCause(causes=(), status=RootCauseStatus.FOLLOW_UP)}
    )
    data = emit(issue).content
    assert b"root_cause:\n  causes: []\n  status: follow_up\n" in data
    again = reload(Issue, data)
    assert again == issue
    assert emit(again).content == data


def test_an_empty_root_cause_loads_back_for_an_issue_and_a_finding() -> None:
    finding = fixture_text("minimal", RecordType.FINDING).encode() + b"root_cause: {}\n"
    for model, data in ((Issue, ISSUE + b"root_cause: {}\n"), (Finding, finding)):
        record = reload(model, data)
        assert record.root_cause == RootCause()
        assert reload(model, emit(record).content) == record
