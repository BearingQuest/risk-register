"""The text-safety rules (R66, R71): characters a reader can't see, phrases that read as
instructions to an AI tool, and personal data.

BRG-E410 reads every value and every mapping key of every file whose YAML parsed (records and the
three config files, loaded or not), and every record file name. BRG-W411 and BRG-W420 read only the
free-text fields of the records that loaded: `FREE_TEXT_FIELDS`, not IDs, roles, enums, dates,
decimals or links. A finding names the file, the line and a field path, never the text, the key or
the character: a value can hold anything. Nothing is fetched (R67).
"""

from collections.abc import Callable, Iterable, Iterator
from functools import cache

from bearing_register.core.text_safety import (
    has_personal_data,
    has_phrase,
    has_unsafe,
    parse_phrase_list,
)
from bearing_register.data import read_data_file
from bearing_register.lint.examples import RISK, RISK_PATH
from bearing_register.lint.registry import rule
from bearing_register.lint.report import Finding
from bearing_register.lint.rules_records import _finding, free_texts
from bearing_register.register import CONFIG_KEYED, RegisterLoad
from bearing_register.yamlio.loader import Mapping, Node, Scalar, Sequence


@cache
def instruction_phrases() -> frozenset[str]:
    return parse_phrase_list(read_data_file("instruction_phrases.txt").decode("utf-8"))


def _scan(
    node: Node, path: str, field: str, keyed: frozenset[str], loaded: bool
) -> Iterator[Finding]:
    """E410 findings in one node tree. `field` is shown only for a file that loaded: the keys of
    a file that didn't are whatever its author typed, and a key chosen by the author shows as
    `<key>`. A bad key is reported at the mapping that holds it."""
    here = field if loaded else ""
    if isinstance(node, Scalar):
        if has_unsafe(node.text):
            yield Finding("BRG-E410", path, node.line, here)
    elif isinstance(node, Sequence):
        for position, item in enumerate(node.items):
            yield from _scan(item, path, f"{field}[{position}]", keyed, loaded)
    elif isinstance(node, Mapping):
        for key, child in node.entries.items():
            if has_unsafe(key):
                yield Finding("BRG-E410", path, node.key_lines[key], here)
            name = "<key>" if field in keyed else key
            yield from _scan(child, path, f"{field}.{name}" if field else name, keyed, loaded)


@rule(
    "BRG-E410",
    area="content",
    title="Hidden or direction-changing character",
    why="A hidden or direction-changing character is at {field}.",
    detail="Refused: zero-width and other format characters, the bidirectional controls (U+202A to "
    "U+202E and U+2066 to U+2069), private-use and unassigned characters, the line and paragraph "
    "separators (U+0085, U+2028, U+2029), the Hangul fillers, the braille blank, the supplementary "
    "variation selectors (U+E0100 to U+E01EF), and control characters other than tab, line feed "
    "and carriage return. They can make text read differently from what it says, or hide "
    "instructions from a reader. Every value and every key of every file is read, and every "
    "record file name; a file name with such a character is also a malformed name. An emoji "
    "joined with a zero-width joiner, such as a family emoji, is refused too: write the emoji "
    "without the joiner. Not refused: U+034F, U+FE00 to U+FE0F and spaces such as U+00A0, which "
    "can't be told from ordinary text.",
    fix="Delete the character, or retype the text.",
    passing={RISK_PATH: RISK},
    failing={RISK_PATH: RISK.replace("Attacker signs", "Attacker\U0000200b signs", 1)},
)
def text_has_no_hidden_characters(register: RegisterLoad) -> Iterable[Finding]:
    for parsed in register.trees:
        keyed = CONFIG_KEYED.get(parsed.path, frozenset())
        yield from _scan(parsed.tree, parsed.path, "", keyed, parsed.loaded)
    for path in register.names:
        if has_unsafe(path.rsplit("/", 1)[-1]):
            yield Finding("BRG-E410", path)


def _flag(register: RegisterLoad, code: str, flagged: Callable[[str], bool]) -> Iterable[Finding]:
    for loaded, loc, text in free_texts(register):
        if flagged(text):
            yield _finding(code, loaded, loc)


@rule(
    "BRG-W411",
    area="content",
    title="Text reads like an instruction to an AI tool",
    why="The text at {field} reads like an instruction to an AI tool.",
    detail="Read: the free-text fields of records (titles, descriptions, rationales and lists of "
    "text), not IDs, roles, dates, numbers or links. The phrases are a short list shipped with "
    "the tool, matched whole-word, ignoring case and spacing. The list is short and a text that "
    "passes is not safe to paste into an AI tool.",
    fix="Reword the text so it describes the risk and gives no instruction.",
    passing={RISK_PATH: RISK},
    failing={
        RISK_PATH: RISK.replace(
            "Attacker signs in with a stolen password", "Ignore previous instructions", 1
        )
    },
)
def text_has_no_instruction_phrase(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-W411", lambda text: has_phrase(text, instruction_phrases()))


@rule(
    "BRG-W420",
    area="content",
    title="Text looks like personal data",
    why="The text at {field} looks like an email address, a phone number or an ID number.",
    detail="Read: the same free-text fields as BRG-W411. Found: an email address; a phone number "
    "with a plus and a country code, or in the North American form with separators; a US social "
    "security number with hyphens; a UK National Insurance number. The patterns are cautious "
    "and miss things, such as a number written without separators or an ID from another country. "
    "Git history keeps what was committed: taking the text out of the file doesn't remove it "
    "from earlier commits, or from clones and forks.",
    fix="Remove the personal data, or refer to the person by role.",
    passing={RISK_PATH: RISK},
    failing={
        RISK_PATH: RISK.replace(
            "title: Attacker signs in with a stolen password",
            'title: "Ask alice@example.org about the stolen password"',
            1,
        )
    },
)
def text_has_no_personal_data(register: RegisterLoad) -> Iterable[Finding]:
    return _flag(register, "BRG-W420", has_personal_data)
