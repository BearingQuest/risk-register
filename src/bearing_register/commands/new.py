"""`brg new`: add a record through a short set of questions (R15 to R17, R27, R29).

M1 has the risk path. The order is fixed, and nothing is written until the last answer is in:

1. refuse a folder with no `bearing.yaml`, a config file that is missing or wrong, and any place
   but a branch that is not the default branch (R29), all before the first question;
2. ask what is being added, then the five answers of a risk: title, what could happen, owning
   role, likelihood and impact, with the likelihood and impact levels shown with their numbers;
3. build the record in memory (`emit`) and write it once with `RegisterFs.create_record`.

brg fills the ID, the date, the status `identified`, the type `threat` and a 12-month horizon. It
never commits or pushes: the closing text says the file has to reach the default branch through a
pull request. Nothing a person typed is printed back or logged, and a warning names a field, never
its text.
"""

import logging
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

import typer
from pydantic import ValidationError

from bearing_register import git
from bearing_register.commands.guard import check_default_branch, require_bearing
from bearing_register.core import triage
from bearing_register.core.ids import RecordType, next_id
from bearing_register.core.scales import LIKELIHOOD_BANDS, Band, impact_bands
from bearing_register.core.slug import slugify
from bearing_register.core.text_safety import has_personal_data, has_phrase
from bearing_register.errors import InputError
from bearing_register.lint.baseline import BaselineOptions, default_branch_name, resolve
from bearing_register.lint.report import Finding, render_finding
from bearing_register.lint.rules_text import instruction_phrases
from bearing_register.prompts import LONG_ANSWER, Prompter, StdinPrompter
from bearing_register.register import RegisterLoad, load_register
from bearing_register.registerfs import open_register
from bearing_register.schema.config import AppetiteConfig, RolesConfig
from bearing_register.schema.risk import Risk
from bearing_register.yamlio.emitter import emit

log = logging.getLogger(__name__)

TITLE_MAX = 200  # the model's limit for a title; the prompt's default is 500
HORIZON_MONTHS = "12"
_BAD_CONFIG = (
    "bearing.yaml, roles.yaml and appetite.yaml must all be there and be valid; "
    "run brg lint to see what is wrong, or brg init for a new register"
)
_NOT_A_REPOSITORY = "brg new needs a git repository: run git init, then create a branch"
_NO_BRANCH = (
    "brg can't tell which branch HEAD is on (it is detached, or the name is one brg can't use); "
    "check out a branch first"
)
_NO_DEFAULT = (
    "brg can't tell which branch is the default branch; pass --default-branch so it can "
    "check you are not on it"
)
_ON_DEFAULT = "you are on the default branch; create a branch first, then run brg new again"
_UNUSABLE = "brg could not use an answer; nothing was written"
_NOT_COMPARED = (
    "brg could not read the default branch, so it only checked this branch for IDs already used."
)
_UNAVAILABLE = {
    triage.ISSUE: "Issues are not available yet. Nothing was written.",
    triage.FINDING: "Findings are not available yet. Nothing was written.",
    triage.NOT_SURE: "That path is not available yet. Nothing was written.",
}
_NEXT = "Next: commit it on this branch and open a pull request. brg lint checks it there."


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
    prompter and the writer raise; the CLI turns each into a plain message.
    """
    folder = root if root is not None else Path.cwd()
    if default_branch is not None:
        check_default_branch(default_branch)
    require_bearing(folder)
    loaded = load_register(folder)
    roles, appetite = _config(loaded)
    options = BaselineOptions(default_branch)
    _require_a_working_branch(folder, loaded, options)
    ask = prompter if prompter is not None else StdinPrompter()
    baseline = resolve(folder, loaded.bearing, options)
    if baseline.state == "skipped":
        typer.echo(_NOT_COMPARED, err=True)
    choice = ask.choice("What are you adding?", triage.menu_options())
    if choice != triage.RISK:
        typer.echo(_UNAVAILABLE[choice])
        return 1
    used = {str(found) for found in (*loaded.file_ids, *baseline.tip, *baseline.base)}
    risk = _ask_risk(ask, roles, appetite, next_id(RecordType.RISK.prefix, used), today)
    if risk is None:
        typer.echo(_UNAVAILABLE[triage.FINDING])
        return 1
    with open_register(folder) as register:
        name = register.create_record(
            RecordType.RISK, str(risk.id), slugify(risk.title), emit(risk)
        )
    path = f"{RecordType.RISK.folder}/{name}"
    warnings = _warnings(risk, path)
    log.debug("new_finished", extra={"command": "new", "exit_code": 0, "warnings": len(warnings)})
    _report(path, warnings)
    return 0


def _config(loaded: RegisterLoad) -> tuple[RolesConfig, AppetiteConfig]:
    """The roles and the appetite. The three config files must be there and load: the roles and
    the impact bands come from them, and a register lint would refuse is not one to add to. A file
    with any problem lint reports loads as `None`, so a missing or bad file is one check."""
    if loaded.bearing is None or loaded.roles is None or loaded.appetite is None:
        raise InputError(_BAD_CONFIG)
    return loaded.roles, loaded.appetite


def _require_a_working_branch(folder: Path, loaded: RegisterLoad, options: BaselineOptions) -> None:
    """R29: brg never writes to the default branch. Refuse before any question when HEAD is
    detached, the default branch can't be named, or HEAD is on it. No message names a branch."""
    if not git.is_repository(folder):
        raise InputError(_NOT_A_REPOSITORY)
    current = git.current_branch(folder)
    if current is None:
        raise InputError(_NO_BRANCH)
    default = default_branch_name(folder, loaded.bearing, options)
    if default is None:
        raise InputError(_NO_DEFAULT)
    if current == default:
        raise InputError(_ON_DEFAULT)


def _ask_risk(
    ask: Prompter, roles_config: RolesConfig, appetite: AppetiteConfig, new_id: str, today: date
) -> Risk | None:
    """The five answers of a risk (R16), numbered as they are asked. None when a title that reads
    like a gap is switched to a finding (R17), which M1 can't write."""
    title = ask.text("1/5 Title: what could go wrong, in a few words", max_length=TITLE_MAX)
    if triage.sounds_like_gap(title):
        question = f"{triage.GAP_QUESTION}\n{triage.GAP_HINT}"
        if ask.choice(question, triage.GAP_OPTIONS) != triage.KEEP_AS_RISK:
            return None
    what = ask.text(
        "2/5 What could happen? One sentence: Because [cause], [event], so [consequence].",
        max_length=LONG_ANSWER,
    )
    roles = list(roles_config.roles)
    owner = roles[ask.choice("3/5 Owning role, from roles.yaml", roles)]
    likelihood = _ask_level(
        ask, "4/5 Likelihood in the next 12 months", LIKELIHOOD_BANDS, triage.likelihood_line
    )
    edges = appetite.default
    impact = _ask_level(
        ask,
        "5/5 Impact if it happens",
        impact_bands(edges.medium_from, edges.high_from, edges.critical_from),
        triage.impact_line,
    )
    return _risk(new_id, title, what, owner, likelihood, impact, today)


def _ask_level(
    ask: Prompter, question: str, bands: Sequence[Band], line: Callable[[Band], str]
) -> str:
    return bands[ask.choice(question, [line(band) for band in bands])].level.value


def _risk(
    new_id: str, title: str, what: str, owner: str, likelihood: str, impact: str, today: date
) -> Risk:
    """The model, built from text as the loader would give it. An answer the model refuses ends
    the run with a fixed sentence: the answer is not echoed."""
    try:
        return Risk.model_validate(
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
            }
        )
    except ValidationError:
        raise InputError(_UNUSABLE) from None


def _warnings(risk: Risk, path: str) -> list[str]:
    """The text warnings lint would give this file (W411, W420), worded by the rule itself: a
    field name and a fixed sentence, never the text."""
    found: list[Finding] = []
    for name, text in (("title", risk.title), ("what_could_happen", risk.what_could_happen)):
        if has_phrase(text, instruction_phrases()):
            found.append(Finding("BRG-W411", path, None, name))
        if has_personal_data(text):
            found.append(Finding("BRG-W420", path, None, name))
    return [render_finding(finding) for finding in found]


def _report(path: str, warnings: Sequence[str]) -> None:
    """R27: the file, the status, what is left to do and any warning."""
    typer.echo(f"Created {path}")
    typer.echo(f"  status identified · horizon {HORIZON_MONTHS} months · tier unquantified")
    for warning in warnings:
        typer.echo("  " + warning.replace("\n", "\n  "))
    typer.echo(_NEXT)
