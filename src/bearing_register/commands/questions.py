"""What `brg new` and `brg edit` ask the same way: a role, a level, a model built from answers, and
the warnings lint would give the written file.

None of these prints or logs an answer. A model refusal ends the run with a fixed sentence.
"""

from collections.abc import Callable, Sequence

from pydantic import ValidationError

from bearing_register.commands.linking import link_warnings
from bearing_register.core.scales import Band
from bearing_register.core.text_safety import has_personal_data, has_phrase
from bearing_register.errors import InputError
from bearing_register.lint.report import Finding, render_finding
from bearing_register.lint.rules_text import instruction_phrases
from bearing_register.prompts import Prompter
from bearing_register.schema.config import RolesConfig

UNUSABLE = "brg could not use an answer; nothing was written"


def ask_role(ask: Prompter, roles: RolesConfig, question: str) -> str:
    """A role, from `roles.yaml` only."""
    names = list(roles.roles)
    return names[ask.choice(question, names)]


def ask_level(
    ask: Prompter, question: str, bands: Sequence[Band], line: Callable[[Band], str]
) -> str:
    return bands[ask.choice(question, [line(band) for band in bands])].level.value


def build_model[T](validate: Callable[[dict[str, object]], T], data: dict[str, object]) -> T:
    """The model, built from text as the loader would give it. An answer the model refuses ends
    the run with a fixed sentence: the answer is not echoed."""
    try:
        return validate(data)
    except ValidationError:
        raise InputError(UNUSABLE) from None


def warnings_for(path: str, texts: Sequence[tuple[str, str]], ticket: str | None) -> list[str]:
    """The warnings lint would give this file: W411 and W420 for the text fields, W406 and W407
    for a link, each worded by the rule itself (a field name and a fixed sentence, never the
    text)."""
    found: list[Finding] = []
    for name, text in texts:
        if has_phrase(text, instruction_phrases()):
            found.append(Finding("BRG-W411", path, None, name))
        if has_personal_data(text):
            found.append(Finding("BRG-W420", path, None, name))
    found += link_warnings(path, texts, ticket)
    return [render_finding(finding) for finding in found]
