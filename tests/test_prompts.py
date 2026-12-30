"""The prompt layer: what an answer must be, what happens at the limits, and how a person ending
the questions leaves the command (exit 130)."""

import json
import logging
import sys

import pytest
import typer
from _canary import TOKEN, never_shown
from _records import CANARY
from _text import UNSAFE_CODE_POINTS
from typer.testing import CliRunner

from bearing_register import prompts
from bearing_register.cli import CANCELLED, USAGE_ERROR, _run
from bearing_register.errors import (
    NotInteractiveError,
    PromptCancelledError,
    TooManyAttemptsError,
)
from bearing_register.prompts import (
    LONG_ANSWER,
    MAX_ATTEMPTS,
    SHORT_ANSWER,
    ScriptedPrompter,
    StdinPrompter,
)

LINE_SEPARATOR = "\N{LINE SEPARATOR}"
NEXT_LINE = "\x85"


# -- text ---------------------------------------------------------------------------------------


def test_text_is_trimmed() -> None:
    assert ScriptedPrompter(["  hello world \t "]).text("Title") == "hello world"


def test_an_empty_answer_is_refused_when_required_and_asked_again() -> None:
    prompter = ScriptedPrompter(["", "   ", "ok"])
    assert prompter.text("Title") == "ok"
    assert len(prompter.prompts) == 3


def test_an_empty_answer_is_returned_when_the_question_may_be_skipped() -> None:
    prompter = ScriptedPrompter(["  "])
    assert prompter.text("Fix by", required=False) == ""
    assert len(prompter.prompts) == 1


@pytest.mark.parametrize("limit", [SHORT_ANSWER, LONG_ANSWER, 200])
def test_an_answer_at_the_length_limit_is_kept_and_one_over_is_refused(limit: int) -> None:
    assert ScriptedPrompter(["x" * limit]).text("Q", max_length=limit) == "x" * limit
    prompter = ScriptedPrompter(["x" * (limit + 1), "y"])
    assert prompter.text("Q", max_length=limit) == "y"
    assert len(prompter.prompts) == 2


def test_the_limits_are_500_and_4000_and_500_is_the_default() -> None:
    assert (SHORT_ANSWER, LONG_ANSWER) == (500, 4000)
    assert ScriptedPrompter(["x" * 500]).text("Q") == "x" * 500
    assert ScriptedPrompter(["x" * 501, "ok"]).text("Q") == "ok"


def test_the_length_is_counted_after_trimming_and_in_characters() -> None:
    assert ScriptedPrompter([f"  {'x' * 500}  "]).text("Q") == "x" * 500
    assert ScriptedPrompter(["é" * 500]).text("Q") == "é" * 500


@pytest.mark.parametrize("code", UNSAFE_CODE_POINTS)
def test_every_character_e410_flags_is_refused_and_the_question_is_asked_again(code: int) -> None:
    prompter = ScriptedPrompter([f"a{chr(code)}b", "fine"])
    assert prompter.text("Q") == "fine"
    assert len(prompter.prompts) == 2


@pytest.mark.parametrize("separator", [LINE_SEPARATOR, NEXT_LINE])
def test_a_trailing_line_break_character_is_refused_not_trimmed_away(separator: str) -> None:
    prompter = ScriptedPrompter([f"title{separator}", "fine"])
    assert prompter.text("Q") == "fine"
    assert len(prompter.prompts) == 2


def test_a_tab_inside_an_answer_is_allowed() -> None:
    assert ScriptedPrompter(["a\tb"]).text("Q") == "a\tb"


class Recorder(logging.Handler):
    """Keeps every record it is given, whatever its level and whichever logger it came from."""

    def __init__(self) -> None:
        super().__init__(level=0)
        self.texts: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.texts.append(f"{record.getMessage()} {record.__dict__}")


def test_a_refused_answer_is_never_printed_or_logged(capsys: pytest.CaptureFixture[str]) -> None:
    """`caplog` can't be trusted for "never logged": it sees nothing once any earlier test left the
    package logger with propagation off. This handler sits on the root and the package loggers, at
    level 0, so any record from anywhere reaches it."""
    recorder = Recorder()
    loggers = [logging.getLogger(), logging.getLogger("bearing_register")]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(recorder)
        logger.setLevel(0)
    try:
        bad_char = ScriptedPrompter([f"{CANARY}{chr(0x200B)}", "x" * 501 + CANARY, "ok"])
        assert bad_char.text("Q") == "ok"
        logging.getLogger("bearing_register").info("a probe the recorder must see")
    finally:
        for logger, level in zip(loggers, levels, strict=True):
            logger.removeHandler(recorder)
            logger.setLevel(level)
    assert any("a probe the recorder must see" in text for text in recorder.texts)
    out = capsys.readouterr()
    never_shown(CANARY, out.out, out.err, *recorder.texts)


def test_a_refusal_says_one_fixed_sentence(capsys: pytest.CaptureFixture[str]) -> None:
    ScriptedPrompter([f"a{chr(0x202E)}", "x" * 501, "ok"]).text("Q")
    assert capsys.readouterr().err.splitlines() == [
        "That has a character brg can't write (hidden or control).",
        "Keep it to 500 characters.",
    ]
    ScriptedPrompter(["", "ok"]).text("Q")
    assert capsys.readouterr().err.splitlines() == ["This can't be empty."]
    ScriptedPrompter(["4", "1"]).choice("Q", ["a", "b", "c"])
    assert capsys.readouterr().err.splitlines() == ["Type a number from 1 to 3."]
    ScriptedPrompter(["x", "y"]).confirm("Q")
    assert capsys.readouterr().err.splitlines() == ["Type y or n."]


# -- the attempt limit --------------------------------------------------------------------------


def test_the_third_unusable_answer_ends_the_question_and_no_fourth_is_read() -> None:
    assert MAX_ATTEMPTS == 3
    prompter = ScriptedPrompter(["", "", "", "this one is never read"])
    with pytest.raises(TooManyAttemptsError) as caught:
        prompter.text("Title")
    assert str(caught.value) == "too many answers brg could not use; nothing was written"
    assert len(prompter.prompts) == MAX_ATTEMPTS


def test_the_attempts_are_counted_per_question() -> None:
    prompter = ScriptedPrompter(["", "", "a", "", "", "b"])
    assert prompter.text("A") == "a"
    assert prompter.text("B") == "b"


# -- choice and confirm -------------------------------------------------------------------------


def test_a_choice_shows_the_options_numbered_from_1_and_returns_a_zero_based_index(
    capsys: pytest.CaptureFixture[str],
) -> None:
    prompter = ScriptedPrompter(["2"])
    assert prompter.choice("What are you adding?", ["Risk", "Issue", "Finding"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "What are you adding?",
        "  1. Risk",
        "  2. Issue",
        "  3. Finding",
    ]


@pytest.mark.parametrize(("answer", "index"), [("1", 0), (" 3 ", 2), ("14", 13), ("9", 8)])
def test_a_number_in_range_is_the_answer(answer: str, index: int) -> None:
    options = [f"option {n}" for n in range(1, 15)]
    assert ScriptedPrompter([answer]).choice("Q", options) == index


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "0",
        "4",
        "01",
        "-1",
        "+1",
        "1.0",
        "one",
        "\N{ARABIC-INDIC DIGIT THREE}",
        "\N{FULLWIDTH DIGIT ONE}",
        "1 2",
        "1\N{LINE SEPARATOR}",
    ],
)
def test_anything_but_a_number_in_range_is_refused(answer: str) -> None:
    prompter = ScriptedPrompter([answer, "1"])
    assert prompter.choice("Q", ["a", "b", "c"]) == 0
    assert len(prompter.prompts) == 2


@pytest.mark.parametrize(
    ("answer", "expected"),
    [("y", True), ("Y", True), ("yes", True), ("YES", True), ("n", False), ("No", False)],
)
def test_confirm_takes_y_or_n(answer: str, expected: bool) -> None:
    assert ScriptedPrompter([answer]).confirm("Sure?") is expected


def test_confirm_enter_gives_the_default_and_is_refused_without_one() -> None:
    assert ScriptedPrompter([""]).confirm("Sure?", default=True) is True
    assert ScriptedPrompter([""]).confirm("Sure?", default=False) is False
    prompter = ScriptedPrompter(["", "maybe", "n"])
    assert prompter.confirm("Sure?") is False
    assert len(prompter.prompts) == 3


# -- end of input -------------------------------------------------------------------------------


@pytest.mark.parametrize("ask", ["text", "choice", "confirm"])
def test_running_out_of_answers_is_a_cancel_never_an_empty_answer(ask: str) -> None:
    prompter = ScriptedPrompter([])
    with pytest.raises(PromptCancelledError, match="nothing was written"):
        if ask == "text":
            prompter.text("Q", required=False)
        elif ask == "choice":
            prompter.choice("Q", ["a"])
        else:
            prompter.confirm("Q", default=True)


# -- the stdin prompter -------------------------------------------------------------------------


def app_asking(*questions: str, answers: list[str]) -> typer.Typer:
    """A throwaway command that asks `questions` in turn, through `_run` as a real one would."""
    app = typer.Typer()

    def action() -> int:
        prompter = StdinPrompter(is_terminal=lambda: True)
        for question in questions:
            answers.append(prompter.text(question))
        return 0

    @app.command()
    def ask() -> None:
        _run("ask", action)

    return app


def test_the_stdin_prompter_reads_a_line_from_standard_input() -> None:
    answers: list[str] = []
    result = CliRunner().invoke(app_asking("Title", answers=answers), input="  hello  \n")
    assert result.exit_code == 0
    assert answers == ["hello"]
    assert "Title" in result.output


def test_a_refused_line_is_asked_again_on_standard_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said: list[str] = []
    monkeypatch.setattr(prompts.typer, "echo", lambda message, **_: said.append(str(message)))
    answers: list[str] = []
    typed = f"{CANARY}{chr(0x200B)}"
    result = CliRunner().invoke(app_asking("Title", answers=answers), input=f"\n{typed}\nok\n")
    assert result.exit_code == 0
    assert answers == ["ok"]
    assert said == [
        "This can't be empty.",
        "That has a character brg can't write (hidden or control).",
    ]
    # The runner echoes the lines it feeds in, as a terminal does; brg itself never repeats one.
    assert all(CANARY not in message for message in said)


def test_end_of_input_ends_the_command_with_exit_130_and_never_answers_empty() -> None:
    answers: list[str] = []
    result = CliRunner().invoke(app_asking("A", "B", answers=answers), input="one\n")
    assert result.exit_code == CANCELLED == 130
    assert answers == ["one"]
    assert "brg ask: cancelled; nothing was written" in result.output


def test_ctrl_c_ends_the_command_with_exit_130_and_never_answers_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def interrupted(*args: object, **kwargs: object) -> str:
        raise typer.Abort

    monkeypatch.setattr(prompts.typer, "prompt", interrupted)
    answers: list[str] = []
    result = CliRunner().invoke(app_asking("A", answers=answers))
    assert result.exit_code == 130
    assert answers == []
    assert "cancelled; nothing was written" in result.output


def test_a_cancel_logs_only_the_allowed_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "ERROR")
    result = CliRunner().invoke(app_asking("A", answers=[]), input="")
    entries = [json.loads(line) for line in result.output.splitlines() if line.startswith("{")]
    (entry,) = entries
    assert entry["exit_code"] == 130
    assert entry["error_type"] == "PromptCancelledError"
    assert entry["command"] == "ask"


def test_without_a_terminal_the_command_is_refused_with_exit_2_before_any_question() -> None:
    app = typer.Typer()

    @app.command()
    def ask() -> None:
        def action() -> int:
            StdinPrompter()
            return 0

        _run("ask", action)

    result = CliRunner().invoke(app, input=f"{TOKEN}-answer\n")
    assert result.exit_code == USAGE_ERROR == 2
    assert "brg ask: this command asks questions and needs a terminal" in result.output
    never_shown(f"{TOKEN}-answer", result.output)


class FakeStdin:
    def __init__(self, terminal: bool) -> None:
        self.terminal = terminal

    def isatty(self) -> bool:
        return self.terminal


def test_the_default_terminal_check_reads_standard_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", FakeStdin(True))
    StdinPrompter()
    monkeypatch.setattr(sys, "stdin", FakeStdin(False))
    with pytest.raises(NotInteractiveError):
        StdinPrompter()


def test_an_injected_terminal_check_decides() -> None:
    with pytest.raises(NotInteractiveError):
        StdinPrompter(is_terminal=lambda: False)
    StdinPrompter(is_terminal=lambda: True)
