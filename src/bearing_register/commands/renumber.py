"""`brg renumber <ID>`: give a record on this branch the next free ID and update every reference to
it (R10, R29).

The order is fixed, and nothing is written until every new file body is built:

1. refuse, before any question: a bad ID, a folder with no `bearing.yaml`, a config file that is
   missing or wrong, any place but a branch that is not the default branch (R29), a default branch
   brg could not read, no such record, a record that is already on the default branch (merged IDs
   never change), a register with a record file that does not load (its references can't be
   seen), an error lint reports in the record's own file besides the ID clash it exists to fix
   (BRG-E105, BRG-E106), and any file brg would rewrite that has a comment;
2. if two files held the ID and both are new on this branch, list them and ask which to renumber;
3. if any file brg will rewrite is not in brg's standard layout, list them and ask (default no);
4. build every new file body in memory (`emit`), then call `RegisterFs.renumber_record`, which
   checks that no file changed, writes the new file, the referring files and removes the old file
   as one operation, and puts everything back if any step fails.

The new ID is the next free one by the rule `brg new` uses. The references rewritten are the ones
`schema.refs.ref_locations` finds, the same ones lint's BRG-E111 checks. When two files held the
ID, a reference to it could mean either, so none is rewritten: they are listed for the author. A
mention of the ID inside free text is listed by file and field and never changed. brg never commits
or pushes. Nothing a person typed or a file holds is printed back or logged.
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import typer
from pydantic import ValidationError

from bearing_register.commands.guard import (
    check_default_branch,
    ids_in_use,
    require_bearing,
    require_config,
    require_working_branch,
)
from bearing_register.core.ids import RecordId, next_id, parse_id
from bearing_register.core.renumber import candidates, mentions, new_filename
from bearing_register.errors import InputError
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.registry import RULES
from bearing_register.lint.rules_records import free_texts
from bearing_register.lint.runner import check, with_baseline
from bearing_register.prompts import Prompter, StdinPrompter
from bearing_register.register import MODELS, LoadedRecord, RegisterLoad, load_register
from bearing_register.registerfs import Rewrite, open_register
from bearing_register.schema.common import plain_tree
from bearing_register.schema.config import adopter_category_ids
from bearing_register.schema.refs import Loc, field_path, ref_locations, set_at
from bearing_register.schema.taxonomy import CATEGORY_IDS
from bearing_register.yamlio.emitter import Emitted, emit
from bearing_register.yamlio.loader import has_comment, load_mapping

log = logging.getLogger(__name__)

# The two findings renumber exists to fix: an ID in two files, and an ID the default branch holds.
_FIXED_HERE = frozenset({"BRG-E105", "BRG-E106"})
_NOT_COMPARED = (
    "brg could not read the default branch, so it can't tell which records are merged; "
    "nothing was written. Pass --default-branch, or run brg lint to see what is wrong"
)
_DID_NOT_LOAD = (
    "these record files do not load, so brg can't see their references; nothing was written. "
    "Run brg lint to see what is wrong with them:"
)
_LINT_ERROR = (
    "that record's file has an error brg lint reports besides its ID clash; fix it first, "
    "then run brg renumber"
)
_COMMENTS = (
    "these files have a comment, and brg would drop it when it rewrote them; nothing was "
    "written. Move the comments out of them, then run brg renumber again:"
)
_WHICH = "More than one file holds that ID. Which record do you want to give a new ID?"
_REWRITE = (
    "These files are not in brg's standard layout. brg will rewrite them in that layout, "
    "with the same content:"
)
_GO_ON = "Go on?"
_NOTHING_CHANGED = "Nothing was changed."
_COULD_NOT = "brg could not rewrite that record's references; nothing was written"
_FREE_TEXT = "Not changed, because they are in free text (check them by hand):"
_AMBIGUOUS = (
    "Not changed, because two files held {old} and a reference could mean either "
    "(check each by hand):"
)
_NEXT = (
    "Next: run brg lint --require-baseline, then commit it on this branch and open a pull request."
)


@dataclass(frozen=True)
class _Target:
    """One file brg will write: the record, its bytes now, and the references to change in it."""

    entry: LoadedRecord
    original: bytes
    refs: tuple[Loc, ...]


def run(
    root: Path | None,
    id_text: str,
    default_branch: str | None = None,
    prompter: Prompter | None = None,
) -> int:
    """Give the record `id_text` in `root` (default: the current folder) a new ID.

    `default_branch` is the flag's value. `prompter` is for tests; the command line passes none and
    gets a terminal prompter, made only when a question has to be asked. Raises `RegisterFsError`,
    `InputError` and the errors the prompter and the writer raise; the CLI turns each into a plain
    message. Returns 0 when the record was renumbered, and also when the person said no to the
    layout question.
    """
    folder = root if root is not None else Path.cwd()
    if default_branch is not None:
        check_default_branch(default_branch)
    record_id = parse_id(id_text)
    require_bearing(folder)
    loaded = load_register(folder)
    require_config(loaded)
    options = BaselineOptions(default_branch)
    require_working_branch(folder, loaded, options, "renumber")
    loaded = with_baseline(folder, loaded, options)
    baseline = loaded.baseline
    if baseline is None or baseline.state != "compared":
        raise InputError(_NOT_COMPARED)
    wanted = f"{record_id}-"
    files = [path for path in loaded.names if path.rsplit("/", 1)[-1].startswith(wanted)]
    choices = candidates(files, baseline.base.get(record_id))
    _refuse_unloaded(loaded)
    by_path = {entry.path: entry for entry in loaded.records}
    _refuse_errors(loaded, choices)
    ambiguous = len(files) > 1
    # The ID is the same in every candidate, so the same references are rewritten whichever is
    # chosen; when two files held it, none is (they could mean either).
    refs = _references(loaded, record_id)
    others = () if ambiguous else tuple(path for path in refs if path not in choices)
    originals = _read(folder, by_path, (*choices, *others))
    _refuse_comments(originals)
    asker = prompter

    def ask() -> Prompter:
        nonlocal asker
        if asker is None:
            asker = StdinPrompter()
        return asker

    chosen = choices[ask().choice(_WHICH, choices)] if len(choices) > 1 else choices[0]
    own = by_path[chosen]
    targets = [
        _Target(own, originals[chosen], () if ambiguous else refs.get(chosen, ())),
        *(_Target(by_path[path], originals[path], refs[path]) for path in sorted(others)),
    ]
    reformatted = [
        target.entry.path
        for target in targets
        if emit(target.entry.record).content != target.original
    ]
    if reformatted and not ask().confirm(
        "\n".join((_REWRITE, *reformatted, _GO_ON)), default=False
    ):
        typer.echo(_NOTHING_CHANGED)
        return 0
    new_id = next_id(record_id.prefix, ids_in_use(loaded, baseline))
    context = {CATEGORY_IDS: adopter_category_ids(loaded.bearing)}
    bodies = [_rewritten(target, record_id, new_id, context) for target in targets]
    old_name = chosen.rsplit("/", 1)[-1]
    new_name = new_filename(old_name, new_id)
    record_type = own.record_type
    with open_register(folder) as register:
        register.renumber_record(
            Rewrite(record_type, old_name, targets[0].original, bodies[0]),
            new_name,
            [
                Rewrite(
                    target.entry.record_type,
                    target.entry.path.rsplit("/", 1)[-1],
                    target.original,
                    body,
                )
                for target, body in zip(targets[1:], bodies[1:], strict=True)
            ],
        )
    notes = _Notes(
        _mentions(loaded, str(record_id)),
        {path: locs for path, locs in refs.items() if ambiguous},
    )
    log.debug(
        "renumber_finished",
        extra={"command": "renumber", "exit_code": 0, "warnings": notes.count()},
    )
    _report(
        record_id,
        new_id,
        chosen,
        f"{record_type.folder}/{new_name}",
        [(target.entry.path, target.refs) for target in targets[1:]],
        notes,
        reformatted,
    )
    return 0


def _refuse_unloaded(loaded: RegisterLoad) -> None:
    """A record file that did not load has references brg can't see: rewriting around it could
    leave one pointing at the old ID."""
    unloaded = sorted(set(loaded.names) - {entry.path for entry in loaded.records})
    if unloaded:
        raise InputError("\n".join((_DID_NOT_LOAD, *unloaded)))


def _refuse_errors(loaded: RegisterLoad, paths: tuple[str, ...]) -> None:
    """Refuse a candidate whose own file has an error lint reports, other than the two ID clashes
    renumber exists to fix."""
    for finding in check(loaded).findings:
        if (
            finding.path in paths
            and finding.code not in _FIXED_HERE
            and RULES[finding.code].severity == "error"
        ):
            raise InputError(_LINT_ERROR)


def _references(loaded: RegisterLoad, record_id: RecordId) -> dict[str, tuple[Loc, ...]]:
    """Where each loaded record refers to `record_id`, by file path."""
    found: dict[str, tuple[Loc, ...]] = {}
    for entry in loaded.records:
        locs = tuple(loc for loc, value in ref_locations(entry.record) if value == record_id)
        if locs:
            found[entry.path] = locs
    return found


def _read(
    folder: Path, by_path: dict[str, LoadedRecord], paths: tuple[str, ...]
) -> dict[str, bytes]:
    with open_register(folder) as register:
        return {
            path: register.read_record(by_path[path].record_type, path.rsplit("/", 1)[-1])
            for path in paths
        }


def _refuse_comments(originals: dict[str, bytes]) -> None:
    """A comment would be dropped by the rewrite: refuse the whole run, naming the files."""
    commented = sorted(path for path, original in originals.items() if has_comment(original))
    if commented:
        raise InputError("\n".join((_COMMENTS, *commented)))


def _rewritten(target: _Target, old: RecordId, new_id: str, context: dict[str, Any]) -> Emitted:
    """The new file body: the data as written, with the new ID in the record's own `id` (if it is
    the record being renumbered) and at each reference, validated by the record's model and
    emitted. A reference that is still the old ID afterwards is refused."""
    data: object = plain_tree(load_mapping(target.original))
    if target.entry.record.id == old:
        data = set_at(data, ("id",), new_id)
    for loc in target.refs:
        data = set_at(data, loc, new_id)
    try:
        record = MODELS[target.entry.record_type].model_validate(
            cast("dict[str, Any]", data), context=context
        )
    except ValidationError:
        raise InputError(_COULD_NOT) from None
    if target.refs and any(value == old for _, value in ref_locations(record)):
        raise InputError(_COULD_NOT)
    return emit(record)


@dataclass(frozen=True)
class _Notes:
    """What brg left alone, for the report: free-text mentions and, when two files held the ID,
    the references that could mean either. Each is a file and a field name."""

    free_text: list[tuple[str, str]]
    left: dict[str, tuple[Loc, ...]]

    def count(self) -> int:
        return len(self.free_text) + sum(len(locs) for locs in self.left.values())


def _mentions(loaded: RegisterLoad, old: str) -> list[tuple[str, str]]:
    """Each free-text field that names `old`, by file and field. The text is never kept."""
    return sorted(
        {
            (entry.path, field_path(loc))
            for entry, loc, text in free_texts(loaded)
            if mentions(text, old)
        }
    )


def _report(
    old: RecordId,
    new_id: str,
    old_path: str,
    new_path: str,
    changed: list[tuple[str, tuple[Loc, ...]]],
    notes: _Notes,
    reformatted: list[str],
) -> None:
    """The old and new ID and path, each file changed with its field names, what was left alone,
    and what is left to do. Every path is where the file is now: the renumbered record's old path
    is shown as its new one in every list."""

    def now(path: str) -> str:
        return new_path if path == old_path else path

    typer.echo(f"Renumbered {old} to {new_id}")
    typer.echo(f"  {old_path} -> {new_path}")
    for path, locs in changed:
        fields = ", ".join(sorted({field_path(loc) for loc in locs}))
        typer.echo(f"  updated {now(path)}: {fields}")
    if reformatted:
        typer.echo("  rewritten in brg's standard layout: " + ", ".join(map(now, reformatted)))
    if notes.left:
        typer.echo(_AMBIGUOUS.format(old=old))
        for path, locs in sorted((now(path), locs) for path, locs in notes.left.items()):
            typer.echo(f"  {path}: {', '.join(sorted({field_path(loc) for loc in locs}))}")
    if notes.free_text:
        typer.echo(_FREE_TEXT)
        for path, name in sorted((now(path), name) for path, name in notes.free_text):
            typer.echo(f"  {path}: {name}")
    typer.echo(_NEXT)
