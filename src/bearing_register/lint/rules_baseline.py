"""The ID rules and the change rules (R9, R11): what a branch does to the IDs the register holds.

E105 reads the working tree alone. The other four compare it with the default branch's record
IDs, which `lint` reads through git and puts on `register.baseline`: E106 for an ID this branch adds
that the default branch already holds, E310 for an ID the default branch holds and this branch no
longer has a file for, W301 and E301 for a comparison that could not be made. Records are matched
by the ID in the file name, never by path, so a slug rename is the same record. A finding names a
file, never a record's content; E301 and W301 are about the branch as a whole.
"""

from collections import defaultdict
from collections.abc import Iterable

from bearing_register.core.ids import RecordId, parse_id
from bearing_register.core.slug import parse_record_filename
from bearing_register.errors import InputError
from bearing_register.lint.examples import (
    BEARING,
    RISK,
    RISK_PATH,
    RISK_TWO,
    RISK_TWO_PATH,
)
from bearing_register.lint.registry import GitExample, rule
from bearing_register.lint.report import Finding
from bearing_register.register import RegisterLoad

MAIN_BEARING = f"{BEARING}default_branch: main\n"
RISK_THREE_PATH = "risks/R-0003-weak-backups.yaml"
RISK_THREE = RISK.replace("R-0001", "R-0003").replace(
    "Attacker signs in with a stolen password", "Backups cannot be restored after an attack"
)
RISK_TWO_RENAMED_PATH = "risks/R-0002-password-reuse.yaml"

SKIPPED = (
    "the checks that compare with it (BRG-E106, BRG-E310, BRG-W120, BRG-E202 and BRG-E109) did "
    "not run, and nor did the evidence-host checks (BRG-E405 and BRG-W405) unless the folder has "
    "no git history"
)
SKIPPED_DETAIL = (
    "The default branch is named by `--default-branch`, else by the remote's HEAD, else by "
    "`default_branch` in bearing.yaml; bearing.yaml comes last because a pull request can edit "
    "it. The comparison is skipped when no folder is a git repository, when no source names a "
    "branch, when the branch is not in this copy (a shallow checkout, or a remote that lacks it) "
    "or when it shares no history with this branch. A repository with no commits yet has nothing "
    "to compare and passes. The settings that loosen a check (`evidence_domains`, "
    "`title_similarity` and `binary_allow`) are read from bearing.yaml on the default branch, so "
    "BRG-E405 and BRG-W405 wait for the comparison too; only a folder that is not in a git "
    "repository runs them on its own bearing.yaml. Nothing is fetched: fetch the default branch "
    "and its history first, for example with a full checkout in CI."
)
SKIPPED_FIX = (
    "Make the default branch's full history available, or name it with `--default-branch`, "
    "then run lint again."
)


def _files(register: RegisterLoad) -> Iterable[tuple[str, RecordId]]:
    """The path and file-name ID of every record file scanned whose name parses."""
    for path in register.names:
        try:
            yield path, parse_id(parse_record_filename(path.rsplit("/", 1)[-1])[0])
        except InputError:
            continue


def _tree(*pairs: tuple[str, str]) -> dict[str, str]:
    return {"bearing.yaml": MAIN_BEARING, **dict(pairs)}


@rule(
    "BRG-E105",
    area="setup",
    title="Two record files hold one ID",
    why="Two files in this register carry one record ID, so a reference to it could mean either.",
    fix="Run `brg renumber` on one of the records to give it a new ID.",
    passing={RISK_PATH: RISK, RISK_TWO_PATH: RISK_TWO},
    failing={RISK_PATH: RISK, "risks/R-0001-reused-passwords.yaml": RISK},
    detail=(
        "The ID is the one in the file name. This rule looks at the files in the working tree "
        "only; a clash with a record that is on the default branch is BRG-E106. `brg renumber` "
        "never changes a file that is on the default branch, and asks which one to change when "
        "both are new on this branch. It leaves the references to the ID as they are in that "
        "case, because they could mean either record, and lists them."
    ),
)
def duplicate_ids(register: RegisterLoad) -> Iterable[Finding]:
    paths: defaultdict[RecordId, list[str]] = defaultdict(list)
    for path, record_id in _files(register):
        paths[record_id].append(path)
    for clashing in paths.values():
        if len(clashing) > 1:
            for path in clashing:
                yield Finding("BRG-E105", path)


_E106_HISTORY = (
    _tree((RISK_PATH, RISK)),
    _tree((RISK_PATH, RISK), (RISK_TWO_PATH, RISK_TWO)),
)


@rule(
    "BRG-E106",
    area="setup",
    title="This branch adds an ID the default branch already holds",
    why=(
        "Another record on the default branch already has this record's ID, "
        "so merging would give two records one ID."
    ),
    fix="Run `brg renumber` on this record to give it the next free ID.",
    passing=GitExample(
        _tree((RISK_PATH, RISK), (RISK_THREE_PATH, RISK_THREE)), main=_E106_HISTORY, branch_from=0
    ),
    failing=GitExample(
        _tree((RISK_PATH, RISK), ("risks/R-0002-other-title.yaml", RISK_TWO)),
        main=_E106_HISTORY,
        branch_from=0,
    ),
    detail=(
        "An ID counts as added by this branch when it is in the working tree and on the default "
        "branch's tip but not at the merge-base. `brg renumber` gives this branch's record the "
        "next free ID, moves its file and updates every reference to it. Two open pull requests "
        "that add the same new ID are not compared with each other here, because lint reads no "
        "host API: the generated workflow keeps branches up to date and lints every push to the "
        "default branch (R101), so the later pull request fails on this rule. If an earlier "
        "`brg renumber` was killed partway, the record is already in a second file under its "
        "new ID, so don't run it again. Follow the recovery steps at "
        "https://github.com/BearingQuest/risk-register/blob/main/docs/manual/how-to/"
        "fix-an-id-clash.md#if-a-run-was-stopped-part-way"
    ),
)
def reused_id(register: RegisterLoad) -> Iterable[Finding]:
    baseline = register.baseline
    if baseline is None or baseline.state != "compared":
        return
    for path, record_id in _files(register):
        if record_id in baseline.tip and record_id not in baseline.base:
            yield Finding("BRG-E106", path)


_E310_HISTORY = (_tree((RISK_PATH, RISK), (RISK_TWO_PATH, RISK_TWO)),)


@rule(
    "BRG-E310",
    area="change",
    title="A record file that is on the default branch was removed",
    why="This record is on the default branch but has no file here, and records are never deleted.",
    fix="Set the status to closed or superseded instead of deleting the file.",
    passing=GitExample(
        _tree((RISK_PATH, RISK), (RISK_TWO_RENAMED_PATH, RISK_TWO)),
        main=_E310_HISTORY,
        branch_from=0,
    ),
    failing=GitExample(_tree((RISK_PATH, RISK)), main=_E310_HISTORY, branch_from=0),
    detail=(
        "Records are matched by the ID in the file name, so renaming a file to change its slug "
        "passes, and so does a record that this branch created and then removed. A record whose "
        "file fails to load still counts as present. The finding names the file as it is on the "
        "default branch."
    ),
)
def removed_record(register: RegisterLoad) -> Iterable[Finding]:
    baseline = register.baseline
    if baseline is None or baseline.state != "compared":
        return
    for record_id, path in baseline.base.items():
        if record_id not in register.file_ids:
            yield Finding("BRG-E310", path)


_SKIPPED_FILES = _tree((RISK_PATH, RISK))


@rule(
    "BRG-W301",
    area="change",
    title="The comparison with the default branch was skipped",
    why=f"The default branch could not be read, so {SKIPPED}.",
    fix=SKIPPED_FIX,
    passing=GitExample(_SKIPPED_FILES, main=(_SKIPPED_FILES,)),
    failing=GitExample(_SKIPPED_FILES, main=(_SKIPPED_FILES,), trunk="trunk"),
    detail=SKIPPED_DETAIL + " Under `--require-baseline` the same problem is BRG-E301.",
)
def skipped_baseline(register: RegisterLoad) -> Iterable[Finding]:
    baseline = register.baseline
    if baseline is not None and baseline.state == "skipped" and not baseline.required:
        yield Finding("BRG-W301", None)


@rule(
    "BRG-E301",
    area="change",
    title="The default branch can't be read, and a comparison is required",
    why=f"The default branch could not be read and `--require-baseline` was given, so {SKIPPED}.",
    fix=SKIPPED_FIX,
    passing=GitExample(_SKIPPED_FILES, main=(_SKIPPED_FILES,), require=True),
    failing=GitExample(_SKIPPED_FILES, main=(_SKIPPED_FILES,), trunk="trunk", require=True),
    detail=SKIPPED_DETAIL,
)
def required_baseline(register: RegisterLoad) -> Iterable[Finding]:
    baseline = register.baseline
    if baseline is not None and baseline.state == "skipped" and baseline.required:
        yield Finding("BRG-E301", None)
