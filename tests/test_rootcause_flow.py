"""The root-cause chain at the terminal (R21 to R23; R22 is the "Can someone act on this directly?
(y/n)" question after each answer, ending the chain on a yes or at step 5): every ending, the
prompts as asked, and what is never echoed."""

import pytest
from _canary import TOKEN, never_shown

from bearing_register.commands.rootcause import ask_root_cause
from bearing_register.errors import PromptCancelledError, TooManyAttemptsError
from bearing_register.prompts import SHORT_ANSWER, ScriptedPrompter
from bearing_register.schema.issue import RootCause, RootCauseStatus

CANARY = f"Bad-{TOKEN}-Do-Not-Echo"
ZERO_WIDTH_SPACE = "​"
ACT = "Can someone act on this directly? (y/n)"


def run(answers: list[str]) -> tuple[RootCause, ScriptedPrompter]:
    prompter = ScriptedPrompter(answers)
    return ask_root_cause(prompter), prompter


def causes(n: int) -> list[str]:
    return [f"cause {i}" for i in range(1, n + 1)]


@pytest.mark.parametrize("step", [1, 2, 3, 4])
def test_a_yes_at_step_n_ends_the_chain_as_actionable_with_every_cause(step: int) -> None:
    answers: list[str] = []
    for i, cause in enumerate(causes(step), start=1):
        answers += [cause, "y" if i == step else "n"]
    result, prompter = run(answers)
    assert result == RootCause(causes=tuple(causes(step)), status=RootCauseStatus.ACTIONABLE)
    assert prompter.prompts.count(ACT) == step
    assert len(prompter.prompts) == 2 * step


def test_the_fifth_answer_ends_the_chain_as_step_limit_and_asks_nothing_more() -> None:
    answers = [x for cause in causes(5) for x in (cause, "n")][:-1]
    result, prompter = run(answers)
    assert result == RootCause(causes=tuple(causes(5)), status=RootCauseStatus.STEP_LIMIT)
    assert prompter.prompts.count(ACT) == 4
    assert prompter.prompts[-1].startswith("Step 5 of up to 5: ")


def test_a_yes_at_step_five_is_never_asked_for_and_the_chain_is_not_extended() -> None:
    answers = [x for cause in causes(5) for x in (cause, "n")]  # a sixth answer: "n" unused
    result, prompter = run(answers)
    assert result.status is RootCauseStatus.STEP_LIMIT
    assert len(prompter.prompts) == 9


@pytest.mark.parametrize("step", [1, 2, 3, 4, 5])
def test_a_question_mark_at_step_n_saves_the_causes_so_far_as_follow_up(step: int) -> None:
    answers = [x for cause in causes(step - 1) for x in (cause, "n")] + ["?"]
    result, prompter = run(answers)
    assert result == RootCause(causes=tuple(causes(step - 1)), status=RootCauseStatus.FOLLOW_UP)
    assert prompter.prompts[-1].startswith(f"Step {step} of up to 5: ")
    assert prompter.prompts.count(ACT) == step - 1  # the question mark is not asked about


def test_a_question_mark_at_the_first_step_gives_no_causes_and_follow_up() -> None:
    result, prompter = run(["?"])
    assert result.causes == ()
    assert result.status is RootCauseStatus.FOLLOW_UP
    assert prompter.prompts == ["Step 1 of up to 5: What caused this?"]


def test_a_question_mark_with_spaces_around_it_is_trimmed_and_ends_the_chain() -> None:
    result, _ = run(["a", "n", "  ?  "])
    assert result.causes == ("a",)
    assert result.status is RootCauseStatus.FOLLOW_UP


def test_a_question_mark_inside_an_answer_is_an_ordinary_cause() -> None:
    result, _ = run(["not sure?", "y"])
    assert result.causes == ("not sure?",)
    assert result.status is RootCauseStatus.ACTIONABLE


def test_the_prompts_are_asked_exactly_as_worded_with_the_last_answer_in_quotes() -> None:
    _, prompter = run(["No review step", "n", "Nobody owned it", "n", "Staff left", "y"])
    assert prompter.prompts == [
        "Step 1 of up to 5: What caused this?",
        ACT,
        'Step 2 of up to 5: You said: "No review step". What led to that?',
        ACT,
        'Step 3 of up to 5: You said: "Nobody owned it". What led to that?',
        ACT,
    ]


def test_a_long_answer_is_shortened_in_the_next_question_and_kept_whole_in_the_record() -> None:
    long = "word " * 40
    result, prompter = run([long, "n", "b", "y"])
    assert result.causes == (long.strip(), "b")
    echoed = prompter.prompts[2]
    assert echoed == f'Step 2 of up to 5: You said: "{long[:60].rstrip()}…". What led to that?'
    assert long.strip() not in echoed


def test_a_refused_answer_is_never_echoed_and_the_question_is_asked_again(
    capsys: pytest.CaptureFixture[str],
) -> None:
    refused = CANARY + ZERO_WIDTH_SPACE
    result, prompter = run([refused, "ok", "n", "next", "y"])
    assert result.causes == ("ok", "next")
    out = capsys.readouterr()
    assert prompter.prompts[0] == prompter.prompts[1]  # the same first question twice
    assert "hidden or control" in out.err
    never_shown(refused, out.out, out.err, *prompter.prompts)


def test_a_refused_answer_at_a_later_step_is_not_echoed_in_the_following_question(
    capsys: pytest.CaptureFixture[str],
) -> None:
    refused = CANARY + ZERO_WIDTH_SPACE
    _, prompter = run(["ok", "n", refused, "fine", "n", "end", "y"])
    out = capsys.readouterr()
    assert prompter.prompts[2] == 'Step 2 of up to 5: You said: "ok". What led to that?'
    assert prompter.prompts[3] == prompter.prompts[2]
    assert prompter.prompts[5] == 'Step 3 of up to 5: You said: "fine". What led to that?'
    never_shown(refused, out.out, out.err, *prompter.prompts)


def test_an_empty_answer_is_refused_and_asked_again(capsys: pytest.CaptureFixture[str]) -> None:
    result, prompter = run(["", "   ", "ok", "y"])
    assert result.causes == ("ok",)
    assert capsys.readouterr().err.count("This can't be empty.") == 2
    assert prompter.prompts[:3] == ["Step 1 of up to 5: What caused this?"] * 3


def test_three_empty_answers_end_the_command_with_nothing_returned() -> None:
    with pytest.raises(TooManyAttemptsError):
        run(["", "", "", "ok", "y"])


def test_an_answer_over_the_limit_is_refused_and_one_at_the_limit_is_kept(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result, _ = run(["x" * (SHORT_ANSWER + 1), "x" * SHORT_ANSWER, "y"])
    assert result.causes == ("x" * SHORT_ANSWER,)
    assert f"Keep it to {SHORT_ANSWER} characters." in capsys.readouterr().err


def test_the_yes_no_question_has_no_default_so_enter_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result, prompter = run(["a", "", "y"])
    assert result.status is RootCauseStatus.ACTIONABLE
    assert prompter.prompts.count(ACT) == 2
    assert "Type y or n." in capsys.readouterr().err


def test_yes_and_no_are_accepted_in_words_and_any_case() -> None:
    result, _ = run(["a", "No", "b", "YES"])
    assert result.causes == ("a", "b")
    assert result.status is RootCauseStatus.ACTIONABLE


@pytest.mark.parametrize("answers", [[], ["a"], ["a", "n"], ["a", "n", "b"]])
def test_running_out_of_answers_cancels_the_command_and_returns_nothing(
    answers: list[str],
) -> None:
    with pytest.raises(PromptCancelledError):
        run(answers)
