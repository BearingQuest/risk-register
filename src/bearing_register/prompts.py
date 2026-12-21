"""Questions for a person at a terminal: the `Prompter` protocol and its two implementations.

Flow logic (which question comes next, what the answers mean) lives with the commands. This
module only asks one question at a time and hands back an answer brg can write: text with no
character E410 refuses (R66), trimmed and within its length limit, a number from a list, or yes
or no. An answer it can't use gets one fixed sentence and the question again, up to
`MAX_ATTEMPTS`; the answer itself is never printed or logged.
"""

import re
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

import typer

from bearing_register.core.text_safety import has_unsafe
from bearing_register.errors import NotInteractiveError, PromptCancelledError, TooManyAttemptsError

SHORT_ANSWER = 500
LONG_ANSWER = 4000  # "what could happen"
MAX_ATTEMPTS = 3

_NUMBER = re.compile(r"[1-9][0-9]*")  # ASCII digits only: int() would take other scripts and a sign
_YES = frozenset({"y", "yes"})
_NO = frozenset({"n", "no"})


class Prompter(Protocol):
    def choice(self, question: str, options: Sequence[str]) -> int:
        """Show the options numbered from 1; the answer is the number then Enter. Returns the
        0-based index of the option chosen."""
        ...

    def text(
        self,
        question: str,
        *,
        max_length: int = SHORT_ANSWER,
        required: bool = True,
        check: Callable[[str], str | None] | None = None,
    ) -> str:
        """Free text. An empty answer is returned as "" when `required` is false. `check` sees a
        non-empty answer that passed the other rules and returns a fixed sentence to refuse it,
        or None to accept it; the sentence must not repeat the answer."""
        ...

    def confirm(self, question: str, *, default: bool | None = None) -> bool: ...


@dataclass(frozen=True)
class _Refusal:
    message: str


_UNSAFE = _Refusal("That has a character brg can't write (hidden or control).")


class _Asker:
    """The rules every `Prompter` shares. A subclass supplies `_read`, one raw line."""

    def _read(self, prompt: str) -> str:
        raise NotImplementedError

    def _ask[T](self, prompt: str, parse: Callable[[str], T | _Refusal]) -> T:
        for _ in range(MAX_ATTEMPTS):
            raw = self._read(prompt)
            # Before any trimming: str.strip() drops U+0085, U+2028 and U+2029, so a trailing one
            # would vanish instead of being refused. Every kind of question gets the same check.
            result = _UNSAFE if has_unsafe(raw) else parse(raw)
            if not isinstance(result, _Refusal):
                return result
            typer.echo(result.message, err=True)
        raise TooManyAttemptsError("too many answers brg could not use; nothing was written")

    def choice(self, question: str, options: Sequence[str]) -> int:
        typer.echo(question)
        for number, label in enumerate(options, start=1):
            typer.echo(f"  {number}. {label}")

        def parse(raw: str) -> int | _Refusal:
            answer = raw.strip()
            if _NUMBER.fullmatch(answer) and int(answer) <= len(options):
                return int(answer) - 1
            return _Refusal(f"Type a number from 1 to {len(options)}.")

        return self._ask("Enter a number", parse)

    def text(
        self,
        question: str,
        *,
        max_length: int = SHORT_ANSWER,
        required: bool = True,
        check: Callable[[str], str | None] | None = None,
    ) -> str:
        def parse(raw: str) -> str | _Refusal:
            answer = raw.strip()
            if not answer:
                return _Refusal("This can't be empty.") if required else answer
            if len(answer) > max_length:
                return _Refusal(f"Keep it to {max_length} characters.")
            if check is not None and (reason := check(answer)) is not None:
                return _Refusal(reason)
            return answer

        return self._ask(question, parse)

    def confirm(self, question: str, *, default: bool | None = None) -> bool:
        def parse(raw: str) -> bool | _Refusal:
            answer = raw.strip().casefold()
            if answer in _YES:
                return True
            if answer in _NO:
                return False
            if not answer and default is not None:
                return default
            return _Refusal("Type y or n.")

        return self._ask(f"{question} (y/n)", parse)


class StdinPrompter(_Asker):
    """Asks through `typer.prompt`. Refuses to start when stdin is not a terminal.

    Ctrl-C and end of input (Ctrl-D) both reach `typer.prompt` as `typer.Abort`, so they are one
    case: the person stopped, and nothing has been written.
    """

    def __init__(self, is_terminal: Callable[[], bool] | None = None) -> None:
        if not (is_terminal or sys.stdin.isatty)():
            raise NotInteractiveError("this command asks questions and needs a terminal")

    def _read(self, prompt: str) -> str:
        try:
            return str(typer.prompt(prompt, default="", show_default=False))
        except typer.Abort:
            raise PromptCancelledError("cancelled; nothing was written") from None


class ScriptedPrompter(_Asker):
    """Answers from a list, for tests. Running out of answers is the same as end of input."""

    def __init__(self, answers: Iterable[str]) -> None:
        self._answers = iter(answers)
        self.prompts: list[str] = []

    def _read(self, prompt: str) -> str:
        self.prompts.append(prompt)
        try:
            return next(self._answers)
        except StopIteration:
            raise PromptCancelledError("cancelled; nothing was written") from None
