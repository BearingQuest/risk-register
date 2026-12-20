"""The rules that need what a file says, read from the default branch or from HEAD (R12, R14, R40).

W120 compares a new record's title with the others'; E202 compares a record's status with the
status it had at the merge-base; E109 looks at the files HEAD tracks. `lint` reads the content
through git (`lint/content.py`) and puts it on `register.baseline` and `register.binary_files`;
nothing here reads a file or runs git. A finding names a file and a field, never a title, a status
or a byte of content (see report.py).
"""

from collections.abc import Iterable
from fractions import Fraction

from bearing_register.core.lifecycle import allowed
from bearing_register.core.titles import similarity
from bearing_register.lint.examples import (
    BEARING,
    ISSUE,
    ISSUE_PATH,
    RISK,
    RISK_PATH,
)
from bearing_register.lint.registry import GitExample, rule
from bearing_register.lint.report import Finding
from bearing_register.lint.rules_lifecycle import line_of
from bearing_register.register import RegisterLoad
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.config import DEFAULT_SIMILARITY

MAIN_BEARING = f"{BEARING}default_branch: main\n"
SIMILAR_PATH = "risks/R-0002-stolen-passwords.yaml"
_STOLEN = "Attacker signs in with a stolen password"
SIMILAR_RISK = RISK.replace("R-0001", "R-0002").replace(
    _STOLEN, "Attacker signs in with stolen passwords"
)
UNRELATED_RISK = RISK.replace("R-0001", "R-0002").replace(
    _STOLEN, "Backups cannot be restored after a ransomware attack"
)
CLOSED_ISSUE = ISSUE.replace("status: open", "status: closed")
BINARY = "PNG\x00\x01\x02"


def _tree(*pairs: tuple[str, str], bearing: str = MAIN_BEARING) -> dict[str, str]:
    return {"bearing.yaml": bearing, **dict(pairs)}


@rule(
    "BRG-W120",
    area="setup",
    title="A new record's title is close to another record's title",
    why="This new record's title is close to the title of the record in {other}.",
    fix=(
        "Check whether the two describe one risk. If they do, update the existing record "
        "instead of adding this one; if they do not, change the title to say what sets this "
        "one apart."
    ),
    passing=GitExample(
        _tree((RISK_PATH, RISK), (SIMILAR_PATH, UNRELATED_RISK)),
        main=(_tree((RISK_PATH, RISK)),),
        branch_from=0,
    ),
    failing=GitExample(
        _tree((RISK_PATH, RISK), (SIMILAR_PATH, SIMILAR_RISK)),
        main=(_tree((RISK_PATH, RISK)),),
        branch_from=0,
    ),
    detail=(
        "A record is new when its ID is not at the merge-base with the default branch. Its title "
        "is compared with the title of every other record in the working tree, new or not, and of "
        "every record on the default branch's tip, in any record type that has a title: "
        "two new records on one branch are compared with each other, so a similar pair gets a "
        "finding each. The titles are normalised (Unicode NFKC, case-folded, spaces collapsed) "
        "and compared with Python's `difflib`; the finding is at or above `title_similarity` in "
        "bearing.yaml on the default branch (not the branch being linted, so a change takes effect "
        "after it merges), 0.85 when it is left out there, and names the closest record by its "
        "file path; a default branch with no bearing.yaml yet uses the branch's own. "
        "The check is a hint: two titles can differ and still describe one risk, and two "
        "similar titles can describe two. It is skipped when the comparison with the default "
        "branch was skipped."
    ),
)
def similar_titles(register: RegisterLoad) -> Iterable[Finding]:
    baseline = register.baseline
    if baseline is None or baseline.state != "compared":
        return
    configured = register.governing.title_similarity if register.governing else None
    threshold = Fraction(DEFAULT_SIMILARITY if configured is None else configured)
    working = {loaded.record.id for loaded in register.records}
    others: list[tuple[str, str]] = [
        (loaded.record.title, loaded.path)
        for loaded in register.records
        if not isinstance(loaded.record, Acceptance)
    ]
    for record_id, facts in baseline.tip_facts.items():
        if facts.title is not None and record_id not in working:
            others.append((facts.title, baseline.tip[record_id]))
    others.sort(key=lambda item: item[1])
    for loaded in register.records:
        record = loaded.record
        if isinstance(record, Acceptance) or record.id in baseline.base:
            continue
        best: tuple[Fraction, str] | None = None
        for title, path in others:
            if path == loaded.path:
                continue
            ratio = similarity(record.title, title)
            if best is None or ratio > best[0]:
                best = (ratio, path)
        if best is not None and best[0] >= threshold:
            yield Finding(
                "BRG-W120", loaded.path, line_of(loaded.tree, ("title",)), "title", other=best[1]
            )


@rule(
    "BRG-E202",
    area="lifecycle",
    title="Status moved in a way the lifecycle does not allow",
    why="The status moved from its value on the default branch by a step the lifecycle forbids.",
    fix=(
        "Set the status back to the one on the default branch and take the record through the "
        "steps in order, or set it to `closed` or `superseded`; a record that is `closed` or "
        "`superseded` stays that way."
    ),
    passing=GitExample(
        _tree((ISSUE_PATH, CLOSED_ISSUE)), main=(_tree((ISSUE_PATH, ISSUE)),), branch_from=0
    ),
    failing=GitExample(
        _tree((ISSUE_PATH, ISSUE)), main=(_tree((ISSUE_PATH, CLOSED_ISSUE)),), branch_from=0
    ),
    detail=(
        "The status in the working tree is compared with the status the record had at the "
        "merge-base with the default branch. A record goes one step forward (risks: identified, "
        "assessing, active, then accepted or monitored; controls: planned, then active), or to "
        "`closed` or `superseded` from any status, and a risk that is `accepted` or `monitored` "
        "may go back to `active`. Nothing leaves `closed` or `superseded`, not even to the other "
        "one; moving between `accepted` and `monitored` is not a step. A record that is new on "
        "this branch may start at any status. The check is skipped for a record whose file on "
        "either side failed to load, and when the comparison with the default branch was skipped."
    ),
)
def status_sequence(register: RegisterLoad) -> Iterable[Finding]:
    baseline = register.baseline
    if baseline is None or baseline.state != "compared":
        return
    for loaded in register.records:
        before = baseline.base_facts.get(loaded.record.id)
        after = loaded.record.status.value
        if before is not None and not allowed(loaded.record_type, before.status, after):
            yield Finding("BRG-E202", loaded.path, line_of(loaded.tree, ("status",)), "status")


_ALLOWED_BINARY = f"{MAIN_BEARING}binary_allow:\n  - 'docs/**'\n"


@rule(
    "BRG-E109",
    area="setup",
    title="A binary file is tracked outside the allow-list",
    why="This file is binary, and binary files are allowed only at the paths `binary_allow` lists.",
    fix=(
        "Remove the file from the repository, or add its path to `binary_allow` in bearing.yaml "
        "in a pull request that merges first."
    ),
    passing=GitExample(
        _tree((RISK_PATH, RISK), bearing=_ALLOWED_BINARY),
        main=(_tree((RISK_PATH, RISK), ("docs/logo.png", BINARY), bearing=_ALLOWED_BINARY),),
        branch_from=0,
    ),
    failing=GitExample(
        _tree((RISK_PATH, RISK)),
        main=(_tree((RISK_PATH, RISK), ("docs/logo.png", BINARY)),),
        branch_from=0,
    ),
    detail=(
        "A file is binary when a NUL byte is among its first 8,000 bytes, the test git itself "
        "uses; only that much of a file is read. The files checked are the ones HEAD tracks, in "
        "the whole repository, not only the register's folder. A binary file that is not "
        "committed is not seen: the check is made on the committed files, as CI sees them. "
        "`binary_allow` is a list of path patterns from the repository root (`docs/**` allows "
        "everything under `docs/`); left out, no binary file is allowed. The list is read from "
        "bearing.yaml on the default branch, not from the branch being linted, so a change to "
        "`binary_allow` takes effect only after it merges: adding a binary file takes two pull "
        "requests, the allow-list first and then the file. Only when the default branch has no "
        "bearing.yaml yet, as on a first commit, is the branch's own copy used. If the default "
        "branch's bearing.yaml is there but can't be loaded, or the comparison with the default "
        "branch was skipped, the check does not run and BRG-W301 (or BRG-E301) says so. Nothing "
        "is checked when no folder is a git repository, or the repository has no commits yet."
    ),
)
def binary_files(register: RegisterLoad) -> Iterable[Finding]:
    for path in register.binary_files or ():
        yield Finding("BRG-E109", path)
