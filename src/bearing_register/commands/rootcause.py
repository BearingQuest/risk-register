"""The root-cause chain at the terminal (R21, R22, R23): what `brg new` runs after the fields of an
Issue or a Finding.

The rules and the wording are in `core/rootcause.py`. This asks the questions and returns the
`RootCause` the answers make. It writes nothing and does not catch a cancelled or refused prompt:
Ctrl-C, end of input and a third unusable answer leave the command, and the caller writes once,
after the last answer, so nothing is saved for them. `?` is different: it ends the chain and the
causes so far are kept.
"""

from collections.abc import Callable

from bearing_register.core import rootcause
from bearing_register.prompts import Prompter
from bearing_register.schema.issue import RootCause, RootCauseStatus


def ask_root_cause(ask: Prompter, check: Callable[[str], str | None] | None = None) -> RootCause:
    """Run the chain. `check` is passed to every cause question: a cause it refuses is asked
    again, counted in the three attempts, and never echoed."""
    causes: list[str] = []
    for step in range(1, rootcause.MAX_STEPS + 1):
        answer = ask.text(rootcause.prompt(step, causes[-1] if causes else None), check=check)
        if rootcause.follows_up(answer):
            return _chain(causes, rootcause.FOLLOW_UP)
        causes.append(answer)
        ended = rootcause.status_after_answer(step)
        if ended is None:
            ended = rootcause.status_after_confirm(ask.confirm(rootcause.ACT_QUESTION))
        if ended is not None:
            return _chain(causes, ended)
    raise AssertionError("the chain ends at its last step")  # pragma: no cover


def _chain(causes: list[str], status: str) -> RootCause:
    return RootCause(causes=tuple(causes), status=RootCauseStatus(status))
