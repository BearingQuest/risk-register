"""The 27 mutants of PR 16 (`brg edit`), rebuilt from the "Mutation results for PR 16" row of
docs/decisions.md against the code as it is now.
Run: make mutate MUTANTS=tests/mutation/mutants/pr16.py

The row names each mutant in words only, so each `old` text here is chosen from today's code. The
covering files are the row's: the edit tests and the comment detector's, plus the module's own
test file for a mutant outside `commands/edit.py`. A mutant those files miss is still judged by the
whole-suite re-run.
"""

from mutation.model import Mutant

EDIT = "src/bearing_register/commands/edit.py"
LIFECYCLE = "src/bearing_register/core/lifecycle.py"
TRIAGE = "src/bearing_register/core/triage.py"
EMITTER = "src/bearing_register/yamlio/emitter.py"
LOADER = "src/bearing_register/yamlio/loader.py"
IDS = "src/bearing_register/core/ids.py"

# The module's own test file first, then the fast comment detector's, then the edit tests: with
# `-x`, the sooner a test that sees the mutant runs, the sooner the mutant is caught.
DETECTOR = "tests/test_comment_detector.py"
EDIT_TESTS = (DETECTOR, "tests/test_edit.py", "tests/test_edit_e2e.py")
LIFECYCLE_TESTS = ("tests/test_lifecycle.py", *EDIT_TESTS)
TRIAGE_TESTS = ("tests/test_triage.py", *EDIT_TESTS)
EMITTER_TESTS = ("tests/test_emitter.py", *EDIT_TESTS)
IDS_TESTS = ("tests/test_ids.py", *EDIT_TESTS)

MUTANTS = [
    Mutant(
        "a comment dropped silently",
        EDIT,
        "if has_comment(original):",
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "the default-branch guard dropped",
        EDIT,
        'require_working_branch(folder, loaded, options, "edit")',
        "pass",
        EDIT_TESTS,
    ),
    Mutant(
        "a status move allowed forbids",
        LIFECYCLE,
        "if status not in (base, current) and allowed(record_type, base, status)",
        "if status not in (base, current)",
        LIFECYCLE_TESTS,
    ),
    Mutant(
        "a gate field skipped",
        EDIT,
        "        if not absent:\n",
        "        if len(absent) < 2:\n",
        EDIT_TESTS,
    ),
    Mutant(
        "a field already present asked again and overwritten",
        EDIT,
        "_validate(model, data, context).model_dump()",
        "{}",
        EDIT_TESTS,
    ),
    Mutant(
        "the file written before the last answer",
        EDIT,
        "data = _ask_gate(gate, entry, original, target, context)",
        "with open_register(folder) as early:\n"
        "        early.replace_record(\n"
        "            record_type,\n"
        "            name,\n"
        "            emit(\n"
        "                _validate(\n"
        "                    MODELS[record_type],\n"
        '                    {**plain_tree(load_mapping(original)), "status": target},\n'
        "                    context,\n"
        "                )\n"
        "            ),\n"
        "        )\n"
        "    data = _ask_gate(gate, entry, original, target, context)",
        EDIT_TESTS,
    ),
    Mutant(
        "Ctrl-C swallowed so a partial file is written",
        EDIT,
        "data = _ask_gate(gate, entry, original, target, context)",
        "try:\n"
        "        data = _ask_gate(gate, entry, original, target, context)\n"
        "    except Exception:\n"
        '        data = {**plain_tree(load_mapping(original)), "status": target}',
        EDIT_TESTS,
    ),
    Mutant(
        "the layout confirmation skipped",
        EDIT,
        "if emit(entry.record).content != original and not ask.confirm(_REWRITE, default=False):",
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "the layout question defaulting to yes",
        EDIT,
        "ask.confirm(_REWRITE, default=False)",
        "ask.confirm(_REWRITE, default=True)",
        EDIT_TESTS,
    ),
    Mutant(
        "computed written (the emitter's never-written set emptied)",
        EMITTER,
        'NEVER_WRITTEN = frozenset({"computed"})',
        "NEVER_WRITTEN = frozenset()",
        EMITTER_TESTS,
    ),
    Mutant(
        "the ID shape loosened",
        IDS,
        "(?P<number>[0-9]{4}|[1-9][0-9]{4,})",
        "(?P<number>[0-9]+)",
        IDS_TESTS,
    ),
    Mutant(
        "a closed record edited",
        EDIT,
        "if current in TIERS[record_type][-1]:",
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "the menu built from the current status instead of the merge-base status",
        EDIT,
        "found = list(moves(entry.record_type, base, current))",
        "found = list(moves(entry.record_type, current, current))",
        EDIT_TESTS,
    ),
    Mutant(
        "the stale-file check dropped",
        EDIT,
        "if register.read_record(record_type, name) != original:",
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "a # inside a quoted string called a comment",
        LOADER,
        'if start > covered and "#" in text[covered:start]:',
        'if "#" in text[covered:end]:',
        EDIT_TESTS,
    ),
    Mutant(
        "a block-header comment missed",
        LOADER,
        'if "#" in header:',
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "a record with a lint error edited",
        EDIT,
        "if _has_error(loaded, entry):",
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "accepted offered with no acceptance",
        EDIT,
        "and not _covered(loaded, entry):",
        "and False:",
        EDIT_TESTS,
    ),
    Mutant(
        "the approval note dropped",
        EDIT,
        'if after == "accepted":',
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "the milestone date rule too loose (any text accepted)",
        TRIAGE,
        "return NOT_A_DATE if parse_date(text) is None else None",
        "return None",
        TRIAGE_TESTS,
    ),
    Mutant(
        "the milestone date rule too strict (a past date refused)",
        TRIAGE,
        "return NOT_A_DATE if parse_date(text) is None else None",
        "given = parse_date(text)\n"
        "    if given is None:\n"
        "        return NOT_A_DATE\n"
        "    return BEFORE_TODAY if given < date.today() else None",
        TRIAGE_TESTS,
    ),
    Mutant(
        "superseded_by naming the record itself",
        EDIT,
        "if other.record_type is record_type and other.record.id != record_id",
        "if other.record_type is record_type",
        EDIT_TESTS,
    ),
    Mutant(
        "status not written",
        EDIT,
        'return {**data, "status": target}',
        "return data",
        EDIT_TESTS,
    ),
    Mutant(
        "a second file with the same ID not refused",
        EDIT,
        "if len(files) > 1:",
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "warnings not reported",
        EDIT,
        "warnings = warnings_for(entry.path, gate.texts, None)",
        "warnings: list[str] = []",
        EDIT_TESTS,
    ),
    Mutant(
        "nothing to offer not handled",
        EDIT,
        "if not options_offered:",
        "if False:",
        EDIT_TESTS,
    ),
    Mutant(
        "the file's own status kept in the menu",
        LIFECYCLE,
        "if status not in (base, current) and allowed(record_type, base, status)",
        "if status not in (base,) and allowed(record_type, base, status)",
        LIFECYCLE_TESTS,
    ),
]
