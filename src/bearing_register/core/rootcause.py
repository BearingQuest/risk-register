"""The root-cause chain's rules (R21, R22, R23, R24): pure text and rules, no I/O.

After the fields of an Issue or a Finding, brg asks what caused it, then what led to that answer,
up to `MAX_STEPS` times. After each answer it asks whether someone can act on the cause directly.
A yes ends the chain as `actionable`, the fifth answer ends it as `step_limit`, and `?` alone ends
it as `follow_up`. The prompts never use the word "why" (R24); the docs explain the method.

The status words are the schema's `RootCauseStatus` values; `core/` imports no schema, so a test
checks that they match.
"""

import unicodedata

MAX_STEPS = 5
ACTIONABLE = "actionable"
STEP_LIMIT = "step_limit"
FOLLOW_UP = "follow_up"
FOLLOW_UP_MARK = "?"
ACT_QUESTION = "Can someone act on this directly?"

# How much of the last answer the next question shows. Only what the person typed and the prompt
# layer accepted is shown; a longer answer is cut for the question and kept whole in the record.
ECHO_LIMIT = 60
_ELLIPSIS = "…"

_FIRST_QUESTION = "What caused this?"
_VARIATION_SELECTORS = range(0xFE00, 0xFE10)
_SKIN_TONES = range(0x1F3FB, 0x1F400)
_REGIONAL_INDICATORS = range(0x1F1E6, 0x1F200)


def header(step: int) -> str:
    """ "Step N of up to 5"."""
    if not 1 <= step <= MAX_STEPS:
        raise ValueError(f"step {step} is outside 1 to {MAX_STEPS}")
    return f"Step {step} of up to {MAX_STEPS}"


def prompt(step: int, previous: str | None) -> str:
    """The question for a step. Step 1 has no earlier answer; every later step shows the last one,
    shortened, in double quotes."""
    head = header(step)
    if step == 1:
        if previous is not None:
            raise ValueError("step 1 has no earlier answer")
        return f"{head}: {_FIRST_QUESTION}"
    if previous is None:
        raise ValueError(f"step {step} needs the earlier answer")
    return f'{head}: You said: "{shorten(previous)}". What led to that?'


def _continues_previous(text: str, index: int) -> bool:
    """Whether the character at `index` belongs to the same displayed character as the one before.

    No grapheme library is allowed here, so this covers what E410 lets through: combining marks,
    variation selectors, skin-tone modifiers and the second letter of a flag. (E410 refuses the
    joiner, so emoji sequences built with it can't occur.)
    """
    code = ord(text[index])
    if unicodedata.category(text[index]).startswith("M"):
        return True
    if code in _VARIATION_SELECTORS or code in _SKIN_TONES:
        return True
    if code in _REGIONAL_INDICATORS:
        run = 0
        while index - run - 1 >= 0 and ord(text[index - run - 1]) in _REGIONAL_INDICATORS:
            run += 1
        return run % 2 == 1
    return False


def shorten(answer: str, limit: int = ECHO_LIMIT) -> str:
    """The answer as it is shown in the next question: whole if it fits, otherwise cut at or before
    `limit` characters, never inside a displayed character, with an ellipsis."""
    if len(answer) <= limit:
        return answer
    cut = limit
    while cut > 0 and _continues_previous(answer, cut):
        cut -= 1
    return answer[:cut].rstrip() + _ELLIPSIS


def follows_up(answer: str) -> bool:
    """Whether the answer is `?` alone. The prompt layer has already trimmed it."""
    return answer == FOLLOW_UP_MARK


def status_after_answer(step: int) -> str | None:
    """`step_limit` when this was the last step, otherwise the chain goes on to the question."""
    return STEP_LIMIT if step >= MAX_STEPS else None


def status_after_confirm(can_act: bool) -> str | None:
    """`actionable` on a yes; on a no the chain goes on."""
    return ACTIONABLE if can_act else None
