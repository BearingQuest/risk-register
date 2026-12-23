"""The mutants of PR 17 (`brg renumber`): the three m1.md names ("PR 13-17 mutations"), the eight
the PR's brief adds, and the ones the undo, the stale-file check, the refusals (a merged record
whose file was renamed among them) and the checks on the rewritten body need.
Run: make mutate MUTANTS=tests/mutation/mutants/pr17.py

Each `old` text is chosen from the code as it is in this PR. The covering files are the renumber
tests, with the module's own test file first so a mutant is caught as early as `-x` allows. A mutant
those files miss is still judged by the whole-suite re-run.
"""

from mutation.model import Mutant

RENUMBER = "src/bearing_register/commands/renumber.py"
CORE = "src/bearing_register/core/renumber.py"
REFS = "src/bearing_register/schema/refs.py"
GUARD = "src/bearing_register/commands/guard.py"
REGISTERFS = "src/bearing_register/registerfs.py"

COMMAND_TESTS = (
    "tests/test_renumber.py",
    "tests/test_renumber_refs.py",
    "tests/test_renumber_e2e.py",
)
CORE_TESTS = ("tests/test_renumber_core.py", *COMMAND_TESTS)
REFS_TESTS = ("tests/test_refs.py", "tests/test_renumber_refs.py", *COMMAND_TESTS)
FS_TESTS = ("tests/test_registerfs_renumber.py", *COMMAND_TESTS)

MUTANTS = [
    # -- from m1.md ----------------------------------------------------------------------
    Mutant(
        "renumber skips one reference field",
        REFS,
        'if isinstance(value, RecordId) and loc != ("id",):',
        'if isinstance(value, RecordId) and loc != ("id",) and loc[0] != "related":',
        REFS_TESTS,
    ),
    Mutant(
        "renumber accepts a merged ID",
        CORE,
        "        if not others:\n            raise InputError(MERGED)\n",
        "        if not others:\n            return (merged,)\n",
        CORE_TESTS,
    ),
    Mutant(
        "the default-branch guard is dropped",
        RENUMBER,
        '    require_working_branch(folder, loaded, options, "renumber")\n',
        "    pass\n",
        COMMAND_TESTS,
    ),
    # -- from the PR's brief -------------------------------------------------------------
    Mutant(
        "the old file is left behind",
        REGISTERFS,
        "            self._remove_record(record_type, old.filename)\n",
        "            pass\n",
        FS_TESTS,
    ),
    Mutant(
        "a reference in an issue is missed",
        RENUMBER,
        "if value == record_id)",
        'if value == record_id and not entry.path.startswith("issues/"))',
        COMMAND_TESTS,
    ),
    Mutant(
        "a reference in a finding is missed",
        RENUMBER,
        "if value == record_id)",
        'if value == record_id and not entry.path.startswith("findings/"))',
        COMMAND_TESTS,
    ),
    Mutant(
        "a reference in a control is missed",
        RENUMBER,
        "if value == record_id)",
        'if value == record_id and not entry.path.startswith("controls/"))',
        COMMAND_TESTS,
    ),
    Mutant(
        "a reference in an acceptance is missed",
        RENUMBER,
        "if value == record_id)",
        'if value == record_id and not entry.path.startswith("acceptances/"))',
        COMMAND_TESTS,
    ),
    Mutant(
        "a mention in free text is rewritten",
        RENUMBER,
        "    data: object = plain_tree(load_mapping(target.original))\n",
        "    data: object = plain_tree(\n"
        "        load_mapping(target.original.replace(str(old).encode(), new_id.encode()))\n"
        "    )\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "a referring file with a comment is rewritten",
        RENUMBER,
        "    _refuse_comments(originals)\n",
        "    pass\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "the layout question is skipped",
        RENUMBER,
        "    if reformatted and not ask().confirm(",
        "    if False and not ask().confirm(",
        COMMAND_TESTS,
    ),
    Mutant(
        "a failure partway leaves a half-renumbered tree (an OS error)",
        REGISTERFS,
        "        except OSError:\n            self._undo_renumber(made, undone)\n",
        "        except OSError:\n            pass\n",
        FS_TESTS,
    ),
    Mutant(
        "an error that is not an OS error leaves a half-renumbered tree",
        REGISTERFS,
        "        except BaseException:\n            self._undo_renumber(made, undone)\n",
        "        except BaseException:\n            pass\n",
        FS_TESTS,
    ),
    Mutant(
        "Ctrl-C leaves a half-renumbered tree",
        REGISTERFS,
        "        except KeyboardInterrupt:\n            self._undo_renumber(made, undone)\n",
        "        except KeyboardInterrupt:\n            pass\n",
        FS_TESTS,
    ),
    Mutant(
        "the undo does not put a replaced file back",
        REGISTERFS,
        '                if step.kind == "replaced":',
        "                if False:",
        FS_TESTS,
    ),
    Mutant(
        "the undo does not make the removed old file again",
        REGISTERFS,
        "                    self._create_file(folder, step.filename, path, step.before)\n",
        "                    pass\n",
        FS_TESTS,
    ),
    Mutant(
        "the undo leaves the new file in place",
        REGISTERFS,
        "        self._undo(made)\n",
        "        pass\n",
        FS_TESTS,
    ),
    Mutant(
        "the new ID can collide with one on the default branch's tip",
        GUARD,
        "(*loaded.file_ids, *baseline.tip, *baseline.base)",
        "(*loaded.file_ids, *baseline.base)",
        ("tests/test_renumber.py", "tests/test_new.py"),
    ),
    Mutant(
        "the new ID can collide with one at the merge-base",
        GUARD,
        "(*loaded.file_ids, *baseline.tip, *baseline.base)",
        "(*loaded.file_ids, *baseline.tip)",
        ("tests/test_renumber.py", "tests/test_new.py"),
    ),
    Mutant(
        "the new ID can collide with one in the working tree",
        GUARD,
        "(*loaded.file_ids, *baseline.tip, *baseline.base)",
        "(*baseline.tip, *baseline.base)",
        ("tests/test_renumber.py", "tests/test_new.py"),
    ),
    Mutant(
        "the wrong one of two duplicate files is changed",
        RENUMBER,
        "choices[ask().choice(_WHICH, choices)]",
        "choices[1 - ask().choice(_WHICH, choices)]",
        COMMAND_TESTS,
    ),
    Mutant(
        "the merged file is the one offered for a change",
        CORE,
        "path for path in paths if path != merged",
        "path for path in paths if path == merged",
        CORE_TESTS,
    ),
    # -- the refusals, the stale-file check and the references of two files ---------------
    Mutant(
        "the stale-file check is skipped",
        REGISTERFS,
        "            if self.read_record(item.record_type, item.filename) != item.before:\n",
        "            if False:\n",
        FS_TESTS,
    ),
    Mutant(
        "a record file that does not load is not refused",
        RENUMBER,
        "    _refuse_unloaded(loaded)\n",
        "    pass\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "an error in the record's own file is not refused",
        RENUMBER,
        "    _refuse_errors(loaded, choices)\n",
        "    pass\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "the clash renumber exists to fix is refused as an error",
        RENUMBER,
        '_FIXED_HERE = frozenset({"BRG-E105", "BRG-E106"})',
        '_FIXED_HERE = frozenset({"BRG-E105"})',
        COMMAND_TESTS,
    ),
    Mutant(
        "a default branch brg could not read is not refused",
        RENUMBER,
        '    if baseline is None or baseline.state != "compared":\n',
        "    if False:\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "references to a duplicated ID are rewritten",
        RENUMBER,
        "    others = () if ambiguous else tuple(",
        "    others = () if False else tuple(",
        COMMAND_TESTS,
    ),
    Mutant(
        "the record's own references to itself are rewritten when two files held the ID",
        RENUMBER,
        "() if ambiguous else refs.get(chosen, ())",
        "refs.get(chosen, ())",
        COMMAND_TESTS,
    ),
    Mutant(
        "a merged record whose file was renamed is renumbered",
        CORE,
        "    if len(paths) == 1:\n        raise InputError(MERGED)\n",
        "    if len(paths) == 1:\n        return tuple(paths)\n",
        CORE_TESTS,
    ),
    Mutant(
        "a renamed merged record and a new file with its ID: both are offered",
        CORE,
        "    raise InputError(CANT_TELL)\n",
        "    return tuple(sorted(paths))\n",
        CORE_TESTS,
    ),
    Mutant(
        "a body the model refuses is not refused",
        RENUMBER,
        "    except ValidationError:\n        raise InputError(_COULD_NOT) from None\n",
        "    except ValidationError:\n        raise\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "a reference left on the old ID is not refused",
        RENUMBER,
        "    if target.refs and any(value == old for _, value in ref_locations(record)):\n"
        "        raise InputError(_COULD_NOT)\n",
        "    if False:\n        raise InputError(_COULD_NOT)\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "the report names the renumbered record by its old path",
        RENUMBER,
        "        return new_path if path == old_path else path\n",
        "        return path\n",
        COMMAND_TESTS,
    ),
    Mutant(
        "the free-text list names the renumbered record by its old path",
        RENUMBER,
        "sorted((now(path), name) for path, name in notes.free_text)",
        "sorted((path, name) for path, name in notes.free_text)",
        COMMAND_TESTS,
    ),
    Mutant(
        "the list of references left names the renumbered record by its old path",
        RENUMBER,
        "sorted((now(path), locs) for path, locs in notes.left.items())",
        "sorted((path, locs) for path, locs in notes.left.items())",
        COMMAND_TESTS,
    ),
    Mutant(
        "a longer ID counts as a mention",
        CORE,
        "(?![0-9])",
        "",
        CORE_TESTS,
    ),
    Mutant(
        "no mention in free text is listed",
        RENUMBER,
        "            if mentions(text, old)\n",
        "            if False\n",
        COMMAND_TESTS,
    ),
]
