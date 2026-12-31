"""`brg init`: set up an empty register and the files around it (R2, R3, R4, R6).

The order is fixed and nothing is written until every answer is in:

1. refuse unless the folder is the top of a git working tree, and refuse if any file or folder
   brg would write is already there (R6);
2. ask: empty register or sample, the owning roles and their GitHub usernames, the governance
   role, the three band edges and the default branch, all through the `Prompter`;
3. build every file in memory (`emit` for the three config files, `scaffold` for the workflow,
   CODEOWNERS and the pull request template);
4. write them through `RegisterFs.create_new_register`, which checks the targets again and removes
   what it made if anything fails.

brg never commits, pushes or talks to a network: the closing text says the new files have to reach
the default branch through a pull request.
"""

import logging
from collections.abc import Callable, Sequence
from pathlib import Path

import typer
from pydantic import ValidationError
from pydantic_core import PydanticCustomError

from bearing_register import __version__
from bearing_register.core.roles import SAMPLE_ROLES, split_names, starting_approvals
from bearing_register.errors import InputError, TooManyAttemptsError
from bearing_register.git import is_worktree_top, remote_head
from bearing_register.prompts import MAX_ATTEMPTS, Prompter, StdinPrompter
from bearing_register.registerfs import CONFIG_FILES, SCAFFOLD_FILES, open_register
from bearing_register.scaffold import (
    render_codeowners,
    render_pull_request_template,
    render_workflow,
)
from bearing_register.schema.common import parse_role
from bearing_register.schema.config import (
    RESERVED_APPROVERS,
    AppetiteConfig,
    BearingConfig,
    RolesConfig,
    parse_branch,
    parse_github_user,
)
from bearing_register.yamlio.emitter import emit

log = logging.getLogger(__name__)

MAX_ROLES = 20
MAX_MEMBERS = 20
_REMOTE_PREFIX = "refs/remotes/origin/"
_SAMPLE_UNAVAILABLE = "The sample register is not available yet. Nothing was written."
_BAD_ROLE = (
    "Write a role as lowercase letters, digits and hyphens, not already chosen, and not "
    "owning-role or owning-executive."
)
_BAD_USERS = (
    f"Write 1 to {MAX_MEMBERS} GitHub usernames: letters, digits and single hyphens, "
    "separated by commas."
)
_BAD_EDGES = "The edges must be dollar amounts above 0 that rise: medium, then high, then critical."
_BAD_BRANCH = "Write a branch name such as main or release/2026.1."
FIRST_ROLE_QUESTION = "Which role owns risks in this register?"
LATER_ROLE_QUESTION = "Which other role owns risks? Choose Done when the list is complete."
GOVERNANCE_QUESTION = (
    "Which role is the governance role? It approves changes to roles, appetite and mode, "
    "and the High and Critical tiers."
)
_WORKFLOW = SCAFFOLD_FILES[0]
_START = ("Start empty", "Copy the Lantern Bay sample")


def run(
    root: Path | None, default_branch: str | None = None, prompter: Prompter | None = None
) -> int:
    """Set up a register in `root` (default: the current folder). Returns the exit code.

    `default_branch` is the flag's value. `prompter` is for tests; the command line passes none and
    gets a terminal prompter. Raises `RegisterFsError`, `InputError` and the errors the prompter
    and the writer raise; the CLI turns each into a plain message.
    """
    folder = root if root is not None else Path.cwd()
    if default_branch is not None:
        _check_branch(default_branch)
    with open_register(folder) as register:
        if not is_worktree_top(folder):
            raise InputError(
                "brg init runs at the top of a git working tree: run `git init` first, "
                "or change to the repository's top folder"
            )
        register.require_free_targets()
        ask = prompter if prompter is not None else StdinPrompter()
        if ask.choice("Start an empty register, or copy the sample?", _START) == 1:
            typer.echo(_SAMPLE_UNAVAILABLE)
            return 1
        roles = _ask_roles(ask)
        members = {role: _ask_members(ask, role) for role in roles}
        governance = _ask_governance(ask, roles)
        edges = _ask_edges(ask)
        branch = default_branch or _default_branch(folder) or _ask_branch(ask)
        bearing, roles_config, appetite = _configs(branch, roles, members, governance, edges)
        register.create_new_register(
            [
                ("bearing.yaml", emit(bearing)),
                ("roles.yaml", emit(roles_config)),
                ("appetite.yaml", emit(appetite)),
            ],
            [
                (SCAFFOLD_FILES[0], render_workflow(__version__, branch)),
                (SCAFFOLD_FILES[1], render_codeowners(roles_config)),
                (SCAFFOLD_FILES[2], render_pull_request_template()),
            ],
        )
    log.debug("init_finished", extra={"command": "init", "exit_code": 0})
    _closing(branch)
    return 0


def _check_branch(name: str) -> None:
    try:
        parse_branch(name)
    except PydanticCustomError:
        raise InputError("--default-branch is not a branch name brg can write") from None


def _default_branch(folder: Path) -> str | None:
    """The branch the remote's HEAD names, if the repository has one and it is a safe name."""
    ref = remote_head(folder)
    if ref is None or not ref.startswith(_REMOTE_PREFIX):
        return None
    name = ref.removeprefix(_REMOTE_PREFIX)
    try:
        return parse_branch(name)
    except PydanticCustomError:
        return None


def _ask_valid[T](
    ask: Prompter, question: str, parse: Callable[[str], T], refusal: str, max_length: int = 500
) -> T:
    """Ask until `parse` takes the answer, up to `MAX_ATTEMPTS` times. The refusal is a fixed
    sentence: the answer is never printed or logged."""
    for _ in range(MAX_ATTEMPTS):
        answer = ask.text(question, max_length=max_length)
        try:
            return parse(answer)
        except PydanticCustomError, ValueError, ValidationError:
            typer.echo(refusal, err=True)
    raise TooManyAttemptsError("too many answers brg could not use; nothing was written")


def _ask_roles(ask: Prompter) -> list[str]:
    """Roles one at a time, from the list or typed, until the person says done (at least one)."""
    labels = dict(SAMPLE_ROLES)
    chosen: list[str] = []
    while len(chosen) < MAX_ROLES:
        offered = [slug for slug, _ in SAMPLE_ROLES if slug not in chosen]
        options = [labels[slug] for slug in offered] + ["Add your own"]
        if chosen:
            options.append("Done")
        question = LATER_ROLE_QUESTION if chosen else FIRST_ROLE_QUESTION
        index = ask.choice(question, options)
        if chosen and index == len(options) - 1:
            break
        if index < len(offered):
            chosen.append(offered[index])
        else:
            chosen.append(_ask_own_role(ask, chosen))
    return chosen


def _ask_own_role(ask: Prompter, chosen: Sequence[str]) -> str:
    def parse(answer: str) -> str:
        role = parse_role(answer)
        if role in RESERVED_APPROVERS or role in chosen:
            raise ValueError
        return role

    return _ask_valid(
        ask, "Name the role (lowercase letters, digits and hyphens)", parse, _BAD_ROLE
    )


def _ask_members(ask: Prompter, role: str) -> tuple[str, ...]:
    def parse(answer: str) -> tuple[str, ...]:
        names = split_names(answer)
        if not names or len(names) > MAX_MEMBERS:
            raise ValueError
        return tuple(parse_github_user(name) for name in names)

    return _ask_valid(
        ask, f"GitHub usernames of the {role} role, separated by commas", parse, _BAD_USERS
    )


def _ask_governance(ask: Prompter, roles: Sequence[str]) -> str:
    if len(roles) == 1:
        return roles[0]
    index = ask.choice(GOVERNANCE_QUESTION, roles)
    return roles[index]


def _ask_edges(ask: Prompter) -> tuple[str, str, str]:
    """The three band edges, as dollar amounts in plain digits. A set the schema refuses is asked
    again, up to `MAX_ATTEMPTS` times."""
    for _ in range(MAX_ATTEMPTS):
        edges = (
            ask.text("Where does Medium start? Loss in dollars, such as 100000", max_length=30),
            ask.text("Where does High start? Above that, such as 1000000", max_length=30),
            ask.text("Where does Critical start? Above that, such as 5000000", max_length=30),
        )
        try:
            _appetite(edges)
        except ValidationError:
            typer.echo(_BAD_EDGES, err=True)
        else:
            return edges
    raise TooManyAttemptsError("too many answers brg could not use; nothing was written")


def _ask_branch(ask: Prompter) -> str:
    return _ask_valid(ask, "What is the default branch called?", parse_branch, _BAD_BRANCH, 255)


def _appetite(edges: tuple[str, str, str]) -> AppetiteConfig:
    medium, high, critical = edges
    return AppetiteConfig.model_validate(
        {"default": {"medium_from": medium, "high_from": high, "critical_from": critical}}
    )


def _configs(
    branch: str,
    roles: Sequence[str],
    members: dict[str, tuple[str, ...]],
    governance: str,
    edges: tuple[str, str, str],
) -> tuple[BearingConfig, RolesConfig, AppetiteConfig]:
    """The three config models, built from text as the loader would give it. `bearing.yaml` carries
    `mode: live` (R3) and the default branch as a last resort for `brg lint`."""
    bearing = BearingConfig.model_validate({"mode": "live", "default_branch": branch})
    approvals = starting_approvals(governance)
    roles_config = RolesConfig.model_validate(
        {
            "roles": {role: {"members": members[role]} for role in roles},
            "approvals": approvals,
            "governance": governance,
        }
    )
    return bearing, roles_config, _appetite(edges)


def _closing(branch: str) -> None:
    """What was written and what is left to do (R4, R101), in a fixed text."""
    typer.echo("Wrote:")
    for name in (*CONFIG_FILES, *SCAFFOLD_FILES):
        typer.echo(f"  {name}")
    typer.echo("  risks/, issues/, findings/, controls/ and acceptances/ (empty)")
    typer.echo("")
    typer.echo("Before the first risk:")
    typer.echo(
        "  1. Review the approvers in roles.yaml. Low and Medium start as the owning role; "
        "High and Critical start as the governance role."
    )
    typer.echo("  2. Make the `lint` and `gitleaks` checks required on your Git host.")
    typer.echo(
        f'  3. In the ruleset for "{branch}", turn on "Require branches to be up to date before '
        'merging" (a second pull request is then re-checked after the first merges).'
    )
    typer.echo(
        '  4. In the same ruleset, turn on "Require review from Code Owners". Until then '
        ".github/CODEOWNERS only requests reviews."
    )
    typer.echo("")
    typer.echo(
        "The new files must reach the default branch through a pull request. "
        "brg did not commit or push."
    )
    typer.echo(
        f"The workflow in {_WORKFLOW} installs brg {__version__} from PyPI. "
        "It can only run once that version is on PyPI."
    )
