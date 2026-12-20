"""Checks `brg lint` and `brg new` make before they do anything else."""

from pathlib import Path

from pydantic_core import PydanticCustomError

from bearing_register.errors import InputError
from bearing_register.registerfs import open_register
from bearing_register.schema.config import parse_branch

NO_BEARING = "no bearing.yaml here; run brg init or pass --root"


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
