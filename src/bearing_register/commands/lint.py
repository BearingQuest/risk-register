"""`brg lint`: check a register and print the findings."""

import logging
from pathlib import Path

import typer
from pydantic_core import PydanticCustomError

from bearing_register.commands.guard import require_bearing
from bearing_register.errors import InputError
from bearing_register.lint.baseline import BaselineOptions
from bearing_register.lint.report import render
from bearing_register.lint.runner import exit_status, lint
from bearing_register.schema.config import parse_branch

log = logging.getLogger(__name__)


def run(
    root: Path | None, default_branch: str | None = None, require_baseline: bool = False
) -> int:
    """Lint `root` (default: the current folder, never found by walking up). Returns the exit code.

    The default branch is read through git and compared with. `default_branch` is the flag's
    value; `require_baseline` makes an unreadable default branch an error, not a warning.

    Raises `RegisterFsError` when the register folder can't be opened and `InputError` for a
    branch name git would not accept, or when the folder has no `bearing.yaml`.
    """
    if default_branch is not None:
        _check_branch(default_branch)
    folder = root if root is not None else Path.cwd()
    require_bearing(folder)
    options = BaselineOptions(default_branch, require_baseline)
    result = lint(folder, options)
    typer.echo(render(result))
    status = exit_status(result)
    log.debug(
        "lint_finished",
        extra={
            "command": "lint",
            "exit_code": status,
            "errors": result.errors,
            "warnings": result.warnings,
            "records": result.records,
        },
    )
    return status


def _check_branch(name: str) -> None:
    try:
        parse_branch(name)
    except PydanticCustomError:
        raise InputError("--default-branch is not a branch name brg can pass to git") from None
