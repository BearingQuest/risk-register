"""The lint rule registry.

A rule is its documentation: code, title, why, a fix line and a passing and a failing example
register. `brg explain` prints these objects and the R94 test runs them, so the text can't drift
from the behavior. A bad registration fails at import, so a rule with no fix text, no examples or
a code outside its group never ships.

A rule also holds its check: a function that takes the loaded register and yields findings. A rule
whose findings `load_register` already produces holds `no_findings`.

A rule may carry more than one why sentence, one per problem kind (`KINDS`, a closed set). The kind
comes from the loader's own error type or a rule's own check, never from a record's value.

A message is one plain sentence (R35): registration refuses a `why` or a variant sentence that holds
more than one. Whatever else a reader needs goes in the rule's `detail`, which only `brg explain`
shows. No user-facing text (title, why, detail, fix) names a milestone; the milestones in `RESERVED`
are for the code's own checks.
"""

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from bearing_register.lint.report import Finding
    from bearing_register.register import RegisterLoad

CODE_PATTERN = re.compile(r"^BRG-[EW][0-9]{3}$")
# A full stop, question mark or exclamation mark with more text after it ends one sentence and
# starts another. A dot inside a name (roles.yaml) is followed by a letter, not a space.
SENTENCE_BREAK = re.compile(r"[.!?]\s+\S|\n")
MILESTONE = re.compile(r"\bM[1-4]\b")

type Area = Literal["setup", "lifecycle", "change", "content"]
type Severity = Literal["error", "warning"]
type Example = Mapping[str, str]
type Check = Callable[[RegisterLoad], Iterable[Finding]]

# The problem kinds a rule may give its own sentence: a required field that is missing, a field
# that another field's value requires, and a record that names itself.
KINDS = frozenset({"missing", "condition", "self"})

# R38: the hundreds digit of the code says the area.
AREA_DIGITS: dict[str, frozenset[str]] = {
    "setup": frozenset("01"),
    "lifecycle": frozenset("2"),
    "change": frozenset("3"),
    "content": frozenset("4"),
}

# Codes held back for a later milestone; `brg explain` says which.
RESERVED: Mapping[str, str] = MappingProxyType(
    {"BRG-E101": "M2", "BRG-W110": "M2", "BRG-W021": "M3", "BRG-E214": "M3"}
)


class GitExample(dict[str, str]):
    """An example whose rule compares with the default branch, so it needs a git history.

    The mapping is the working tree, as for any example. `main` holds the full file trees committed
    in order on the branch named `trunk`. HEAD then sits on a branch `work` that starts after
    commit number `branch_from` (None: HEAD stays on the trunk). `require` is
    `--require-baseline`. The test helper builds the repository; nothing in `src/` does.
    """

    def __init__(
        self,
        files: Mapping[str, str],
        *,
        main: tuple[Mapping[str, str], ...] = (),
        branch_from: int | None = None,
        trunk: str = "main",
        require: bool = False,
    ) -> None:
        super().__init__(files)
        self.main = main
        self.branch_from = branch_from
        self.trunk = trunk
        self.require = require


@dataclass(frozen=True)
class Variant:
    """The why sentence for one problem kind, and a failing example that gives that kind.

    `fix` is the variant's own Fix line; without one the rule's applies.
    """

    why: str
    failing: Example
    fix: str | None = None


def no_findings(register: RegisterLoad) -> Iterable[Finding]:
    """The check of a rule whose findings come from `load_register`."""
    return ()


@dataclass(frozen=True)
class Rule:
    """`why` is the one sentence of the message and may hold a `{field}` and an `{other}` token.

    A finding of a kind in `variants` uses that variant's sentence instead, and its Fix line when
    it has one. `detail` is more explanation that `brg explain` shows and a lint message never does.
    """

    code: str
    severity: Severity
    area: Area
    title: str
    why: str
    fix: str
    passing: Example
    failing: Example
    check: Check = no_findings
    variants: Mapping[str, Variant] = field(default_factory=dict)
    detail: str = ""

    def fix_for(self, kind: str) -> str:
        """The Fix line for a finding of this kind: the variant's own, else the rule's."""
        variant = self.variants.get(kind)
        return variant.fix if variant and variant.fix else self.fix


RULES: dict[str, Rule] = {}


def rule[F: Check](
    code: str,
    *,
    area: Area,
    title: str,
    why: str,
    fix: str,
    passing: Example,
    failing: Example,
    variants: Mapping[str, Variant] | None = None,
    detail: str = "",
) -> Callable[[F], F]:
    """Register a rule, with the decorated function as its check, and return it unchanged."""
    if not CODE_PATTERN.fullmatch(code):
        raise ValueError(f"{code!r} is not a rule code like BRG-E108")
    if code in RESERVED:
        raise ValueError(f"{code} is reserved for {RESERVED[code]}")
    if code in RULES:
        raise ValueError(f"{code} is already registered")
    if code[5] not in AREA_DIGITS[area]:
        raise ValueError(f"{code} is outside the {area} group (R38)")
    if not fix.strip():
        raise ValueError(f"{code} has no Fix text")
    if SENTENCE_BREAK.search(why.strip()):
        raise ValueError(f"{code} why is more than one sentence (R35)")
    found = dict(variants or {})
    texts = (title, why, detail, fix)
    variant_texts = (text for v in found.values() for text in (v.why, v.fix or ""))
    for text in (*texts, *variant_texts):
        if MILESTONE.search(text):
            raise ValueError(f"{code} text names a milestone")
    if not passing or not failing:
        raise ValueError(f"{code} needs a passing and a failing example")
    for kind, variant in found.items():
        _check_variant(code, kind, variant)
    severity: Severity = "error" if code[4] == "E" else "warning"
    RULES[code] = Rule(
        code, severity, area, title, why, fix, passing, failing, variants=found, detail=detail
    )

    def keep(function: F) -> F:
        RULES[code] = replace(RULES[code], check=function)
        return function

    return keep


def _check_variant(code: str, kind: str, variant: Variant) -> None:
    if kind not in KINDS:
        raise ValueError(f"{code} has a variant for {kind!r}, which is not a problem kind")
    if not variant.failing:
        raise ValueError(f"{code} variant {kind!r} needs a failing example")
    if SENTENCE_BREAK.search(variant.why.strip()):
        raise ValueError(f"{code} variant {kind!r} is more than one sentence (R35)")
    if variant.fix is not None and not variant.fix.strip():
        raise ValueError(f"{code} variant {kind!r} has an empty Fix text")
    try:
        variant.why.format(field="x", other="x")
    except KeyError, IndexError, ValueError:
        raise ValueError(f"{code} variant {kind!r} has a sentence `format` can't fill") from None
