"""The rules `load_register` already enforces, registered so lint reports and explains them.

Each finding comes from `load_register`; the function the decorators sit on (`no_findings`) marks
that. The rules that compare records are in `rules_records.py`. Messages are rendered from `why`
and `fix` only (see report.py).
"""

from collections.abc import Iterable
from typing import TYPE_CHECKING

from bearing_register.lint.examples import (
    BEARING,
    OVERSIZE,
    RISK,
    RISK_PATH,
    risk_with,
)
from bearing_register.lint.registry import Variant, no_findings, rule

if TYPE_CHECKING:
    from bearing_register.lint.report import Finding
    from bearing_register.register import RegisterLoad

PASSING_RISK = {RISK_PATH: RISK}


@rule(
    "BRG-E001",
    area="setup",
    title="File isn't readable UTF-8 YAML",
    why="The file can't be read as one UTF-8 YAML document, so none of it was checked.",
    fix="Save the file as UTF-8 text holding one YAML block of field names and values.",
    passing=PASSING_RISK,
    failing={RISK_PATH: "id: R-0001\ntitle: [unclosed\n"},
)
@rule(
    "BRG-E002",
    area="setup",
    title="YAML feature not allowed",
    why="The file uses a YAML feature the format doesn't allow, such as an anchor, a tag, "
    "a merge key or a repeated key, because it hides what a value is.",
    fix="Write each value out in full, once.",
    passing=PASSING_RISK,
    failing={RISK_PATH: risk_with("owner: someone-else\n")},
)
@rule(
    "BRG-E003",
    area="setup",
    title="Ambiguous unquoted value",
    why="An unquoted value at {field} would be read by YAML as something other than text.",
    fix="Put the value in quotes.",
    passing=PASSING_RISK,
    failing={
        RISK_PATH: RISK.replace("title: Attacker signs in with a stolen password", "title: no")
    },
)
@rule(
    "BRG-E004",
    area="setup",
    title="Symlink, non-regular file or file over the size limit",
    why="A file or folder in the register is a link, is not a plain file or folder or is over "
    "the size limit, so it was not opened.",
    fix="Replace it with a regular file under 256 KiB, or a real folder, inside the register "
    "folder.",
    passing=PASSING_RISK,
    failing={RISK_PATH: OVERSIZE},
)
@rule(
    "BRG-E005",
    area="setup",
    title="Config file invalid",
    why="A value at {field} doesn't fit the config file format.",
    fix="Change the value to one the field reference allows (docs/fields.md).",
    passing={"bearing.yaml": BEARING},
    failing={"bearing.yaml": "mode: sometimes\n"},
)
@rule(
    "BRG-E100",
    area="setup",
    title="Field fails the schema",
    why="A value at {field} doesn't fit what the field allows.",
    fix="Give the field a value the field reference allows (docs/fields.md).",
    passing=PASSING_RISK,
    failing={RISK_PATH: RISK.replace("owner: security", "owner: Not A Role")},
    variants={
        "missing": Variant(
            why="A required field is missing, at {field}.",
            failing={RISK_PATH: risk_with(drop="owner: security\n")},
        )
    },
)
@rule(
    "BRG-E102",
    area="setup",
    title="Unknown field",
    why="The record uses a field name its format doesn't define, at the line shown.",
    fix="Remove the field, or fix its spelling; field names are fixed.",
    passing=PASSING_RISK,
    failing={RISK_PATH: risk_with("colour: red\n")},
)
@rule(
    "BRG-E103",
    area="setup",
    title="File name or folder doesn't match the record ID",
    why="The file name is malformed, or its ID prefix doesn't match the folder it is in.",
    fix="Rename or move the file to look like risks/R-0042-short-title.yaml.",
    passing=PASSING_RISK,
    failing={"risks/stolen-password.yaml": RISK},
)
@rule(
    "BRG-E108",
    area="setup",
    title="Hand-entered computed value",
    why="A `computed` block was typed by hand, but brg writes it.",
    fix="Remove the `computed` block; brg writes it.",
    passing=PASSING_RISK,
    failing={RISK_PATH: risk_with("computed:\n  score: 9\n")},
)
@rule(
    "BRG-E112",
    area="setup",
    title="Category clash in bearing.yaml",
    why="The categories in bearing.yaml add a shipped category, repeat one or rename one "
    "that isn't shipped.",
    fix="Add only new category ids, once each, and rename only shipped ones.",
    passing={"bearing.yaml": BEARING},
    failing={
        "bearing.yaml": "mode: live\ncategories:\n  add:\n    - id: identity-and-access\n"
        '      name: "Again"\n      covers: "people and sign-in"\n      csf_anchors: [PR.AA]\n'
    },
)
def raised_by_load_register(register: RegisterLoad) -> Iterable[Finding]:
    """The findings above come from `load_register`, not from a check of their own."""
    return no_findings(register)
