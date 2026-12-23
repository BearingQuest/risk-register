"""`brg new`: add a record through a short set of questions (R15 to R20, R25 to R27, R29).

The order is fixed, and nothing is written until the last answer is in:

1. refuse a folder with no `bearing.yaml`, a config file that is missing or wrong, and any place
   but a branch that is not the default branch (R29), all before the first question;
2. ask what is being added: a risk (five answers, with the likelihood and impact levels shown with
   their numbers), an issue (four answers, an optional fix-by date and ticket link) or a finding
   (five answers, and the scanner's finding ID for a scanner); an issue or a finding then runs the
   root-cause chain and asks which risk it belongs to; "Not sure" asks up to three yes/no
   questions and goes on in the path the first yes names;
3. build the record in memory (`emit`) and write it once with `RegisterFs.create_record`.

brg fills the ID, the date and the status (`identified` for a risk, `open` for the others). It
never commits or pushes, and it never edits another file: linking an issue or a finding to a risk
writes the new record alone (R26). Nothing a person typed is printed back or logged, and a warning
names a field, never its text.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import typer

from bearing_register.commands.guard import (
    NOT_COMPARED,
    check_default_branch,
    require_bearing,
    require_config,
    require_working_branch,
)
from bearing_register.commands.linking import (
    RiskLink,
    ask_risk_link,
    refuse_text_links,
    refuse_ticket,
)
from bearing_register.commands.questions import (
    ask_level,
    ask_role,
    build_model,
    warnings_for,
)
from bearing_register.commands.rootcause import ask_root_cause
from bearing_register.core import triage
from bearing_register.core.ids import RecordType, next_id
from bearing_register.core.scales import LIKELIHOOD_BANDS, impact_bands
from bearing_register.core.slug import slugify
from bearing_register.lint.baseline import BaselineOptions, resolve
from bearing_register.prompts import LONG_ANSWER, Prompter, StdinPrompter
from bearing_register.register import RegisterLoad, load_register
from bearing_register.registerfs import open_register
from bearing_register.schema.config import AppetiteConfig, RolesConfig
from bearing_register.schema.finding import Finding as FindingRecord
from bearing_register.schema.issue import Issue, RootCause, RootCauseStatus
from bearing_register.schema.risk import Risk, RiskStatus
from bearing_register.yamlio.emitter import emit

log = logging.getLogger(__name__)

TITLE_MAX = 200  # the model's limit for a title; the prompt's default is 500
HORIZON_MONTHS = "12"
_NEXT = "Next: commit it on this branch and open a pull request. brg lint checks it there."
_NEXT_FOLLOW_UP = (
    "Next: the root-cause chain is marked for follow-up. Finish it in the file, then commit it on "
    "this branch and open a pull request. brg lint checks it there."
)
_CLOSED = frozenset({RiskStatus.CLOSED, RiskStatus.SUPERSEDED})


@dataclass(frozen=True)
class _Setup:
    """What every path needs: the config, the active risks a record can link to, the IDs already
    used, and today's date."""

    roles: RolesConfig
    appetite: AppetiteConfig
    risks: tuple[triage.RiskChoice, ...]
    used: frozenset[str]
    today: date


@dataclass(frozen=True)
class _Switch:
    """A title that reads like a gap was switched to a finding (R17): the title carries over."""

    title: str


@dataclass(frozen=True)
class _Made:
    """A record ready to write, with what `_report` prints about it."""

    record: Risk | Issue | FindingRecord
    record_type: RecordType
    summary: str
    texts: tuple[tuple[str, str], ...]
    ticket: str | None = None
    next_step: str = _NEXT


def run(
    root: Path | None,
    today: date,
    default_branch: str | None = None,
    prompter: Prompter | None = None,
) -> int:
    """Add a record in `root` (default: the current folder). Returns the exit code.

    `today` is the date written to `created`; the command line passes the clock's, a test passes
    its own. `default_branch` is the flag's value. `prompter` is for tests; the command line passes
    none and gets a terminal prompter. Raises `RegisterFsError`, `InputError` and the errors the
    prompter and the writer raise; the CLI turns each into a plain message. Returns 0 when a record
    was written and also when "Not sure" ends with nothing to add.
    """
    folder = root if root is not None else Path.cwd()
    if default_branch is not None:
        check_default_branch(default_branch)
    require_bearing(folder)
    loaded = load_register(folder)
    roles, appetite = require_config(loaded)
    options = BaselineOptions(default_branch)
    require_working_branch(folder, loaded, options, "new")
    ask = prompter if prompter is not None else StdinPrompter()
    baseline = resolve(folder, loaded.bearing, options)
    if baseline.state == "skipped":
        typer.echo(NOT_COMPARED, err=True)
    kind = ask.choice("What are you adding?", triage.menu_options())
    if kind == triage.NOT_SURE:
        sure = _not_sure(ask)
        if sure is None:
            typer.echo(triage.NO_ENTRY_NEEDED)
            return 0
        kind = sure
    used = frozenset(str(found) for found in (*loaded.file_ids, *baseline.tip, *baseline.base))
    setup = _Setup(roles, appetite, _risk_choices(loaded), used, today)
    made = _ask_record(ask, kind, setup)
    if isinstance(made, _Switch):
        made = _ask_finding(ask, setup, made.title)
    with open_register(folder) as register:
        name = register.create_record(
            made.record_type, str(made.record.id), slugify(made.record.title), emit(made.record)
        )
    path = f"{made.record_type.folder}/{name}"
    warnings = warnings_for(path, made.texts, made.ticket)
    log.debug("new_finished", extra={"command": "new", "exit_code": 0, "warnings": len(warnings)})
    _report(path, made, warnings)
    return 0


def _not_sure(ask: Prompter) -> int | None:
    """R20: up to three yes/no questions, in order; the first yes names the path. None when all
    three are no."""
    for question, kind in triage.NOT_SURE_QUESTIONS:
        if ask.confirm(question):
            return kind
    return None


def _ask_record(ask: Prompter, kind: int, setup: _Setup) -> _Made | _Switch:
    if kind == triage.RISK:
        return _ask_risk(ask, setup)
    if kind == triage.ISSUE:
        return _ask_issue(ask, setup)
    return _ask_finding(ask, setup, None)


def _risk_choices(loaded: RegisterLoad) -> tuple[triage.RiskChoice, ...]:
    """The risks an issue or a finding can link to: loaded from the working tree (which is what
    E111 reads) and not closed or superseded (R26)."""
    return tuple(
        triage.RiskChoice(
            entry.record.id,
            entry.record.title,
            entry.record.likelihood.value,
            entry.record.impact.value,
        )
        for entry in loaded.records
        if isinstance(entry.record, Risk) and entry.record.status not in _CLOSED
    )


def _ask_risk(ask: Prompter, setup: _Setup) -> _Made | _Switch:
    """The five answers of a risk (R16), numbered as they are asked. A title that reads like a
    gap is offered a switch to a finding (R17); the title goes with it."""
    title = ask.text(
        "1/5 Title: what could go wrong, in a few words",
        max_length=TITLE_MAX,
        check=refuse_text_links,
    )
    if triage.sounds_like_gap(title):
        question = f"{triage.GAP_QUESTION}\n{triage.GAP_HINT}"
        if ask.choice(question, triage.GAP_OPTIONS) != triage.KEEP_AS_RISK:
            return _Switch(title)
    what = ask.text(
        "2/5 What could happen? One sentence: Because [cause], [event], so [consequence].",
        max_length=LONG_ANSWER,
        check=refuse_text_links,
    )
    owner = _ask_owner(ask, setup, "3/5")
    likelihood = ask_level(
        ask, "4/5 Likelihood in the next 12 months", LIKELIHOOD_BANDS, triage.likelihood_line
    )
    edges = setup.appetite.default
    impact = ask_level(
        ask,
        "5/5 Impact if it happens",
        impact_bands(edges.medium_from, edges.high_from, edges.critical_from),
        triage.impact_line,
    )
    risk = _risk(
        next_id(RecordType.RISK.prefix, setup.used),
        title,
        what,
        owner,
        likelihood,
        impact,
        setup.today,
    )
    summary = f"status identified · horizon {HORIZON_MONTHS} months · tier unquantified"
    return _Made(risk, RecordType.RISK, summary, (("title", title), ("what_could_happen", what)))


def _ask_issue(ask: Prompter, setup: _Setup) -> _Made:
    """R18: four answers, a fix-by date and a ticket link (each skipped with Enter), the
    root-cause chain, then the risk it belongs to (R25)."""
    title = ask.text(
        "1/4 Title: what went wrong, in a few words", max_length=TITLE_MAX, check=refuse_text_links
    )
    what = ask.text(
        "2/4 What happened? A few sentences: what went wrong, and what it affected.",
        max_length=LONG_ANSWER,
        check=refuse_text_links,
    )
    occurred = _ask_event_date(ask, "3/4 When did it happen?", setup.today)
    owner = _ask_owner(ask, setup, "4/4")
    fix_by, ticket = _ask_optional(ask, setup.today)
    cause = ask_root_cause(ask, refuse_text_links)
    link = ask_risk_link(ask, title, setup.risks)
    issue = build_model(
        Issue.model_validate,
        {
            "id": next_id(RecordType.ISSUE.prefix, setup.used),
            "title": title,
            "what_happened": what,
            "occurred_on": occurred,
            "owner": owner,
            "created": setup.today.isoformat(),
            **_shared(cause, link, fix_by, ticket),
        },
    )
    summary = f"status open · {_linked(link)} · {_cause_summary(cause)}"
    return _Made(
        issue,
        RecordType.ISSUE,
        summary,
        _texts((("title", title), ("what_happened", what)), cause, link),
        ticket,
        _next_step(cause),
    )


def _ask_finding(ask: Prompter, setup: _Setup, title: str | None) -> _Made:
    """R19: five answers (the title is already known after a switch from a risk), the scanner's
    finding ID for a scanner, a fix-by date and a ticket link, the root-cause chain, then the risk
    it belongs to."""
    if title is None:
        title = ask.text(
            "1/5 Title: what was found, in a few words",
            max_length=TITLE_MAX,
            check=refuse_text_links,
        )
    what = ask.text(
        "2/5 What was found? A few sentences: what the audit, test, scan or review reported.",
        max_length=LONG_ANSWER,
        check=refuse_text_links,
    )
    source, label = triage.FOUND_BY[
        ask.choice("3/5 Who or what found it?", [name for _, name in triage.FOUND_BY])
    ]
    scanner_id = None
    if source == triage.SCANNER:
        scanner_id = ask.text(
            "Scanner's finding ID, as the scanner shows it",
            max_length=triage.SCANNER_ID_MAX,
            check=triage.refuse_scanner_id,
        )
    found = _ask_event_date(ask, "4/5 When was it found?", setup.today)
    owner = _ask_owner(ask, setup, "5/5")
    fix_by, ticket = _ask_optional(ask, setup.today)
    cause = ask_root_cause(ask, refuse_text_links)
    link = ask_risk_link(ask, title, setup.risks)
    finding = build_model(
        FindingRecord.model_validate,
        {
            "id": next_id(RecordType.FINDING.prefix, setup.used),
            "title": title,
            "what_was_found": what,
            "found_by": source,
            "found_on": found,
            "owner": owner,
            "created": setup.today.isoformat(),
            **({"scanner_finding_id": scanner_id} if scanner_id is not None else {}),
            **_shared(cause, link, fix_by, ticket),
        },
    )
    summary = f"status open · found by {label.lower()} · {_linked(link)} · {_cause_summary(cause)}"
    return _Made(
        finding,
        RecordType.FINDING,
        summary,
        _texts((("title", title), ("what_was_found", what)), cause, link),
        ticket,
        _next_step(cause),
    )


def _ask_owner(ask: Prompter, setup: _Setup, number: str) -> str:
    """The owning role, from `roles.yaml` only."""
    return ask_role(ask, setup.roles, f"{number} Owning role, from roles.yaml")


def _ask_event_date(ask: Prompter, question: str, today: date) -> str:
    """When it happened or was found: `YYYY-MM-DD`, not after today; Enter means today."""
    given = ask.text(
        f"{question} ({triage.DATE_HINT}, Enter for today)",
        required=False,
        check=lambda text: triage.refuse_event_date(text, today),
    )
    return given or today.isoformat()


def _ask_optional(ask: Prompter, today: date) -> tuple[str | None, str | None]:
    """The fix-by date (today or later) and the ticket link, each skipped with Enter."""
    fix_by = ask.text(
        f"Fix-by date, optional ({triage.DATE_HINT}, Enter to skip)",
        required=False,
        check=lambda text: triage.refuse_fix_by(text, today),
    )
    ticket = ask.text(
        "Incident or ticket link, optional (https, Enter to skip)",
        max_length=triage.LINK_MAX,
        required=False,
        check=refuse_ticket,
    )
    return fix_by or None, ticket or None


def _shared(
    cause: RootCause, link: RiskLink, fix_by: str | None, ticket: str | None
) -> dict[str, object]:
    """The fields an issue and a finding share, as text the way the loader would give them."""
    shared: dict[str, object] = {
        "status": "open",
        "root_cause": {"causes": tuple(cause.causes or ()), "status": str(cause.status)},
    }
    if link.risk_id is not None:
        shared["risks"] = (link.risk_id,)
    if link.reason is not None:
        shared["no_risk_reason"] = link.reason
    if fix_by is not None:
        shared["fix_by"] = fix_by
    if ticket is not None:
        shared["ticket_url"] = ticket
    return shared


def _linked(link: RiskLink) -> str:
    if link.risk_id is not None:
        return f"linked to {link.risk_id}"
    return "no risk linked, reason recorded"


def _cause_summary(cause: RootCause) -> str:
    return triage.root_cause_summary(str(cause.status), len(cause.causes or ()))


def _next_step(cause: RootCause) -> str:
    return _NEXT_FOLLOW_UP if cause.status == RootCauseStatus.FOLLOW_UP else _NEXT


def _texts(
    start: tuple[tuple[str, str], ...], cause: RootCause, link: RiskLink
) -> tuple[tuple[str, str], ...]:
    """The free-text fields of an issue or a finding, by the name lint gives them."""
    reason = (("no_risk_reason", link.reason),) if link.reason is not None else ()
    causes = tuple((f"root_cause.causes[{n}]", text) for n, text in enumerate(cause.causes or ()))
    return (*start, *reason, *causes)


def _risk(
    new_id: str, title: str, what: str, owner: str, likelihood: str, impact: str, today: date
) -> Risk:
    """The model, built from text as the loader would give it. An answer the model refuses ends
    the run with a fixed sentence: the answer is not echoed."""
    return build_model(
        Risk.model_validate,
        {
            "id": new_id,
            "type": "threat",
            "status": "identified",
            "title": title,
            "what_could_happen": what,
            "owner": owner,
            "likelihood": likelihood,
            "impact": impact,
            "horizon_months": HORIZON_MONTHS,
            "created": today.isoformat(),
        },
    )


def _report(path: str, made: _Made, warnings: Sequence[str]) -> None:
    """R27: the file, the status, what is left to do and any warning."""
    typer.echo(f"Created {path}")
    typer.echo(f"  {made.summary}")
    for warning in warnings:
        typer.echo("  " + warning.replace("\n", "\n  "))
    typer.echo(made.next_step)
