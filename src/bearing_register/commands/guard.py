"""Checks `brg lint`, `brg new`, `brg edit` and `brg renumber` make before they do anything else."""

from pathlib import Path

from pydantic_core import PydanticCustomError

from bearing_register import git
from bearing_register.core.baseline import Baseline
from bearing_register.errors import InputError
from bearing_register.lint.baseline import BaselineOptions, default_branch_name
from bearing_register.register import RegisterLoad
from bearing_register.registerfs import open_register
from bearing_register.schema.config import AppetiteConfig, RolesConfig, parse_branch

NO_BEARING = "no bearing.yaml here; run brg init or pass --root"
BAD_CONFIG = (
    "bearing.yaml, roles.yaml and appetite.yaml must all be there and be valid; "
    "run brg lint to see what is wrong, or brg init for a new register"
)
NOT_COMPARED = (
    "brg could not read the default branch, so it only checked this branch for IDs already used."
)
_NO_BRANCH = (
    "brg can't tell which branch HEAD is on (it is detached, or the name is one brg can't use); "
    "check out a branch first"
)
_NO_DEFAULT = (
    "brg can't tell which branch is the default branch; pass --default-branch so it can "
    "check you are not on it"
)


def ids_in_use(loaded: RegisterLoad, baseline: Baseline) -> frozenset[str]:
    """Every record ID a new one must not take (PR 13): the files in the working tree (loaded or
    not), the default branch's tip and its merge-base. `brg new` and `brg renumber` both mint the
    next ID from this set, so they can't give two records one."""
    return frozenset(str(found) for found in (*loaded.file_ids, *baseline.tip, *baseline.base))


def require_bearing(root: Path) -> None:
    """Refuse a folder with no `bearing.yaml`: it is not a register, and a lint of it would say
    "0 errors" about nothing. A `bearing.yaml` that is there but wrong is the loader's to report
    (BRG-E005), so only its absence is refused here. Raises `RegisterFsError` when `root` can't be
    opened and `InputError` when the file is absent."""
    with open_register(root) as register:
        if not register.has_config("bearing.yaml"):
            raise InputError(NO_BEARING)


def check_default_branch(name: str) -> None:
    """Refuse a `--default-branch` value brg would not pass to git. The value is not echoed."""
    try:
        parse_branch(name)
    except PydanticCustomError:
        raise InputError("--default-branch is not a branch name brg can use") from None


def require_config(loaded: RegisterLoad) -> tuple[RolesConfig, AppetiteConfig]:
    """The roles and the appetite. The three config files must be there and load: the roles and
    the impact bands come from them, and a register lint would refuse is not one to add to. A file
    with any problem lint reports loads as `None`, so a missing or bad file is one check."""
    if loaded.bearing is None or loaded.roles is None or loaded.appetite is None:
        raise InputError(BAD_CONFIG)
    return loaded.roles, loaded.appetite


def require_working_branch(
    folder: Path, loaded: RegisterLoad, options: BaselineOptions, command: str
) -> None:
    """R29: brg never writes to the default branch. Refuse before any question when HEAD is
    detached, the default branch can't be named, or HEAD is on it. No message names a branch.
    `command` is the name brg shows in the messages (`new`, `edit`)."""
    if not git.is_repository(folder):
        raise InputError(
            f"brg {command} needs a git repository: run git init, then create a branch"
        )
    current = git.current_branch(folder)
    if current is None:
        raise InputError(_NO_BRANCH)
    default = default_branch_name(folder, loaded.bearing, options)
    if default is None:
        raise InputError(_NO_DEFAULT)
    if current == default:
        raise InputError(
            f"you are on the default branch; create a branch first, then run brg {command} again"
        )
