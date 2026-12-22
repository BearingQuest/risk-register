"""`brg edit <ID>`: add the fields a record's next status needs (R28, R29, R40).

The order is fixed, and nothing is written until the last answer is in:

1. refuse, before any question: a bad ID, a folder with no `bearing.yaml`, a config file that is
   missing or wrong, any place but a branch that is not the default branch (R29), a record that is
   not here or did not load, one that is closed or superseded, one with an error lint finds in its
   own file, and a file with a comment brg's writer would drop;
2. if the file is not in brg's standard layout, say it will be rewritten and ask (default no);
3. show the status and the statuses it may move to, built from the default branch's merge-base
   (E202 compares with that), and ask which;
4. ask only the gate fields that move needs and the record lacks, working out what is still missing
   after each answer (a mitigate or a transfer adds its own questions);
5. build the record in memory (`emit`), read the file once more, refuse if its bytes changed, and
   replace it once with `RegisterFs.replace_record`.

brg changes `status` and adds the fields asked for, and nothing else: a field that is already
there is never asked again or overwritten, and `computed` is never written. It never commits or
pushes. Nothing a person typed is printed back or logged, and a warning names a field, never its
text.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import typer
from pydantic import ValidationError

from bearing_register.commands.guard import (
    NOT_COMPARED,
    check_default_branch,
    require_bearing,
    require_config,
    require_working_branch,
)
from bearing_register.commands.linking import refuse_text_links
from bearing_register.commands.questions import UNUSABLE, ask_level, ask_role, warnings_for
from bearing_register.core import triage
from bearing_register.core.ids import RecordId, parse_id
from bearing_register.core.lifecycle import TIERS, Loc, field_name, missing, moves
from bearing_register.core.scales import LIKELIHOOD_BANDS, impact_bands
from bearing_register.errors import InputError
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.registry import RULES
from bearing_register.lint.runner import check, with_baseline
from bearing_register.prompts import LONG_ANSWER, Prompter, StdinPrompter
from bearing_register.register import MODELS, AnyRecord, LoadedRecord, RegisterLoad, load_register
from bearing_register.registerfs import open_register
from bearing_register.schema.acceptance import Acceptance
from bearing_register.schema.common import MAX_ITEMS, plain_tree
from bearing_register.schema.config import (
    AppetiteConfig,
    RolesConfig,
    adopter_category_ids,
    effective_categories,
)
from bearing_register.schema.risk import ResponseKind, Risk
from bearing_register.schema.taxonomy import CATEGORY_IDS
from bearing_register.yamlio.emitter import emit
from bearing_register.yamlio.loader import has_comment, load_mapping

log = logging.getLogger(__name__)

_NO_SUCH_RECORD = "there is no record with that ID in this register"
_DID_NOT_LOAD = "that record's file does not load; run brg lint to see what is wrong with it"
_TWO_FILES = "more than one file holds that ID; run brg lint to see them"
_FINISHED = "that record is closed or superseded, and brg does not change it"
_LINT_ERROR = "that record's file has an error brg lint reports; fix it first, then run brg edit"
_COMMENTS = (
    "that file has a comment, and brg would drop it when it rewrote the file; "
    "nothing was written. Move the comment out of the file, then run brg edit again"
)
_CHANGED = "the file changed while brg was asking; nothing was written. Run brg edit again"
_REWRITE = (
    "This file is not in brg's standard layout. brg will rewrite it in that layout, with the "
    "same content. Go on?"
)
_NOTHING_CHANGED = "Nothing was changed."
_NO_MOVES = "There is no status this record can move to from here."
_NEEDS_ACCEPTANCE = (
    "accepted is not offered: an active acceptance record that names this risk is needed first."
)
_APPROVAL = (
    "Note: brg does not enforce approvals. The pull request review is the approval for this move."
)
_NEXT = "Next: commit it on this branch and open a pull request. brg lint checks it there."
_NOT_ASKED = "brg edit cannot ask for {name} yet; add it to the file by hand, then run brg lint"
_TOO_MANY = "brg could not finish the questions; nothing was written"
_ANOTHER_ACTION = "Add another treatment action?"
_ANOTHER_MILESTONE = "Add another milestone for this action?"
_NOT_A_RECORD = "That is not another record of this kind in this register."
_KIND_LINES = {
    ResponseKind.ACCEPT: "Accept: live with it as it is",
    ResponseKind.AVOID: "Avoid: stop doing what causes it",
    ResponseKind.MITIGATE: "Mitigate: reduce it with planned actions",
    ResponseKind.TRANSFER: "Transfer: pass it on, for example to an insurer",
    ResponseKind.SHARE: "Share: split it with a partner",
}
_INDEX = re.compile(r"\[[0-9]+\]")
# More questions than a record can hold fields: a bug in an asker, not a long answer.
_MAX_ROUNDS = 1000


@dataclass
class _Gate:
    """The questions for the gate fields, and what they were told: the free-text answers (for the
    warnings) and the names of the fields they filled."""

    ask: Prompter
    roles: RolesConfig
    appetite: AppetiteConfig
    categories: tuple[tuple[str, str], ...]
    others: frozenset[str]
    prefix: str
    texts: list[tuple[str, str]] = field(default_factory=list)
    added: list[str] = field(default_factory=list)

    def answer(self, path: Loc) -> object:
        """The value for the gate field at `path`, as text the way the loader would give it."""
        name = _INDEX.sub("[]", field_name(path))
        asker = self._askers().get(name)
        if asker is None:
            raise InputError(_NOT_ASKED.format(name=name))
        if name not in self.added:
            self.added.append(name)
        return asker(path)

    def _askers(self) -> dict[str, Callable[[Loc], object]]:
        return {
            "category": self._category,
            "current_control_baseline": lambda _: self._text(
                "current_control_baseline",
                "Current controls: what is in place today that keeps this risk where it is?",
            ),
            "response.kind": self._kind,
            "response.rationale": lambda _: self._text(
                "response.rationale", "Rationale: the reason for this response, in a sentence"
            ),
            "response.transfer": lambda _: self._text(
                "response.transfer", "Transfer details, such as the insurer or the contract"
            ),
            "assessment.target_residual.likelihood": lambda _: ask_level(
                self.ask,
                "Target likelihood once the treatment is done",
                LIKELIHOOD_BANDS,
                triage.likelihood_line,
            ),
            "assessment.target_residual.impact": lambda _: ask_level(
                self.ask,
                "Target impact once the treatment is done",
                impact_bands(
                    self.appetite.default.medium_from,
                    self.appetite.default.high_from,
                    self.appetite.default.critical_from,
                ),
                triage.impact_line,
            ),
            "treatment.actions": lambda _: self._actions(),
            "treatment.actions[].owner": lambda path: ask_role(
                self.ask, self.roles, f"{_action(path)} Owning role, from roles.yaml"
            ),
            "treatment.actions[].milestones": lambda path: self._milestones(
                _position(path), _action(path)
            ),
            "superseded_by": self._superseded_by,
        }

    def _text(self, name: str, question: str) -> str:
        given = self.ask.text(question, max_length=LONG_ANSWER, check=refuse_text_links)
        self.texts.append((name, given))
        return given

    def _category(self, _: Loc) -> str:
        names = [f"{name} ({identifier})" for identifier, name in self.categories]
        return self.categories[self.ask.choice("Category", names)][0]

    def _kind(self, _: Loc) -> str:
        kinds = list(ResponseKind)
        return kinds[self.ask.choice("Response", [_KIND_LINES[kind] for kind in kinds])].value

    def _superseded_by(self, _: Loc) -> str:
        return self.ask.text(
            f"ID of the record that replaces this one, for example {self.prefix}-0002",
            check=lambda text: None if text in self.others else _NOT_A_RECORD,
        )

    def _actions(self) -> tuple[dict[str, object], ...]:
        actions: list[dict[str, object]] = []
        while True:
            label = f"Action {len(actions) + 1}:"
            position = len(actions)
            description = self.ask.text(
                f"{label} what will be done", max_length=LONG_ANSWER, check=refuse_text_links
            )
            self.texts.append((f"treatment.actions[{position}].description", description))
            owner = ask_role(self.ask, self.roles, f"{label} Owning role, from roles.yaml")
            actions.append(
                {
                    "description": description,
                    "owner": owner,
                    "milestones": self._milestones(position, label),
                }
            )
            if len(actions) >= MAX_ITEMS or not self.ask.confirm(_ANOTHER_ACTION, default=False):
                return tuple(actions)

    def _milestones(self, action: int, label: str) -> tuple[dict[str, object], ...]:
        milestones: list[dict[str, object]] = []
        while True:
            position = len(milestones)
            description = self.ask.text(
                f"{label} milestone {position + 1}: what is done by then",
                max_length=LONG_ANSWER,
                check=refuse_text_links,
            )
            self.texts.append(
                (f"treatment.actions[{action}].milestones[{position}].description", description)
            )
            due = self.ask.text(
                f"{label} milestone {position + 1}: due date ({triage.DATE_HINT})",
                check=triage.refuse_due_date,
            )
            milestones.append({"description": description, "due_on": due})
            if len(milestones) >= MAX_ITEMS or not self.ask.confirm(
                _ANOTHER_MILESTONE, default=False
            ):
                return tuple(milestones)


def _position(path: Loc) -> int:
    """The list position in a path such as `treatment.actions[1].owner`: the first number."""
    return next(step for step in path if isinstance(step, int))


def _action(path: Loc) -> str:
    return f"Action {_position(path) + 1}:"


def run(
    root: Path | None,
    id_text: str,
    default_branch: str | None = None,
    prompter: Prompter | None = None,
) -> int:
    """Move the record `id_text` in `root` (default: the current folder) to its next status.

    `default_branch` is the flag's value. `prompter` is for tests; the command line passes none and
    gets a terminal prompter. Raises `RegisterFsError`, `InputError` and the errors the prompter and
    the writer raise; the CLI turns each into a plain message. Returns 0 when the file was
    rewritten, and also when the person said no to the layout or there is nothing to move to.
    """
    folder = root if root is not None else Path.cwd()
    if default_branch is not None:
        check_default_branch(default_branch)
    record_id = parse_id(id_text)
    require_bearing(folder)
    loaded = load_register(folder)
    roles, appetite = require_config(loaded)
    options = BaselineOptions(default_branch)
    require_working_branch(folder, loaded, options, "edit")
    loaded = with_baseline(folder, loaded, options)
    entry = _find(loaded, record_id)
    record_type = entry.record_type
    current = entry.record.status.value
    if current in TIERS[record_type][-1]:
        raise InputError(_FINISHED)
    if _has_error(loaded, entry):
        raise InputError(_LINT_ERROR)
    name = entry.path.rsplit("/", 1)[-1]
    with open_register(folder) as register:
        original = register.read_record(record_type, name)
    if has_comment(original):
        raise InputError(_COMMENTS)
    ask = prompter if prompter is not None else StdinPrompter()
    baseline = loaded.baseline
    if baseline is None or baseline.state == "skipped":
        typer.echo(NOT_COMPARED, err=True)
        base = current
    else:
        facts = baseline.base_facts.get(record_id)
        base = facts.status if facts is not None else current
    if emit(entry.record).content != original and not ask.confirm(_REWRITE, default=False):
        typer.echo(_NOTHING_CHANGED)
        return 0
    options_offered = _offered(loaded, entry, base, current)
    if not options_offered:
        typer.echo(_NO_MOVES)
        return 0
    target = options_offered[ask.choice(f"{record_id} is {current}. Move it to", options_offered)]
    gate = _Gate(
        ask,
        roles,
        appetite,
        tuple((item.id, item.name) for item in effective_categories(loaded.bearing)),
        frozenset(
            str(other.record.id)
            for other in loaded.records
            if other.record_type is record_type and other.record.id != record_id
        ),
        record_type.prefix,
    )
    context = {CATEGORY_IDS: adopter_category_ids(loaded.bearing)}
    data = _ask_gate(gate, entry, original, target, context)
    model = MODELS[record_type]
    emitted = emit(_validate(model, data, context))
    with open_register(folder) as register:
        if register.read_record(record_type, name) != original:
            raise InputError(_CHANGED)
        register.replace_record(record_type, name, emitted)
    warnings = warnings_for(entry.path, gate.texts, None)
    log.debug("edit_finished", extra={"command": "edit", "exit_code": 0, "warnings": len(warnings)})
    _report(entry.path, current, target, gate.added, warnings)
    return 0


def _find(loaded: RegisterLoad, record_id: RecordId) -> LoadedRecord:
    """The one loaded record with this ID. The file name is taken from the loaded record, never
    from what was typed."""
    wanted = f"{record_id}-"
    files = [path for path in loaded.names if path.rsplit("/", 1)[-1].startswith(wanted)]
    if len(files) > 1:
        raise InputError(_TWO_FILES)
    found = [entry for entry in loaded.records if entry.record.id == record_id]
    if len(found) == 1 and len(files) == 1:
        return found[0]
    if record_id in loaded.file_ids or files:
        raise InputError(_DID_NOT_LOAD)
    raise InputError(_NO_SUCH_RECORD)


def _has_error(loaded: RegisterLoad, entry: LoadedRecord) -> bool:
    """Whether lint reports an error in this record's own file."""
    return any(
        finding.path == entry.path and RULES[finding.code].severity == "error"
        for finding in check(loaded).findings
    )


def _offered(loaded: RegisterLoad, entry: LoadedRecord, base: str, current: str) -> list[str]:
    """The statuses to offer. `accepted` waits for an active acceptance that names the risk, so
    the move passes E201."""
    found = list(moves(entry.record_type, base, current))
    if isinstance(entry.record, Risk) and "accepted" in found and not _covered(loaded, entry):
        found.remove("accepted")
        typer.echo(_NEEDS_ACCEPTANCE)
    return found


def _covered(loaded: RegisterLoad, entry: LoadedRecord) -> bool:
    return any(
        isinstance(other.record, Acceptance)
        and other.record.status.value == "active"
        and other.record.risk == entry.record.id
        for other in loaded.records
    )


def _ask_gate(
    gate: _Gate,
    entry: LoadedRecord,
    original: bytes,
    target: str,
    context: dict[str, Any],
) -> dict[str, object]:
    """The record's data with the gate fields the move needs: ask for the first one missing, put
    the answer in, work out again what is missing, and stop when nothing is."""
    data = cast("dict[str, object]", plain_tree(load_mapping(original)))  # a mapping, always
    model = MODELS[entry.record_type]
    for _ in range(_MAX_ROUNDS):
        absent = missing(entry.record_type, target, _validate(model, data, context).model_dump())
        if not absent:
            return {**data, "status": target}
        place = absent[0].path
        data = _put(data, place, gate.answer(place))
    raise InputError(_TOO_MANY)


def _put(node: object, path: Loc, value: object) -> dict[str, object]:
    return cast("dict[str, object]", _with(node, path, value))


def _with(node: object, path: Loc, value: object) -> object:
    """`node` with `value` at `path`; what is not there is made, and nothing is changed in place."""
    if not path:
        return value
    step, rest = path[0], path[1:]
    if isinstance(step, int):
        items = list(node) if isinstance(node, tuple) else []
        items[step] = _with(items[step], rest, value)
        return tuple(items)
    mapping = dict(node) if isinstance(node, dict) else {}
    mapping[step] = _with(mapping.get(step), rest, value)
    return mapping


def _validate(
    model: type[AnyRecord], data: dict[str, object], context: dict[str, Any]
) -> AnyRecord:
    try:
        return model.model_validate(data, context=context)
    except ValidationError:
        raise InputError(UNUSABLE) from None


def _report(path: str, before: str, after: str, added: list[str], warnings: list[str]) -> None:
    """The file, the move, the fields added by name, any warning, and what is left to do."""
    typer.echo(f"Updated {path}")
    fields = ", ".join(added) if added else "no fields"
    typer.echo(f"  status {before} to {after} · added {fields}")
    for warning in warnings:
        typer.echo("  " + warning.replace("\n", "\n  "))
    if after == "accepted":
        typer.echo(_APPROVAL)
    typer.echo(_NEXT)
