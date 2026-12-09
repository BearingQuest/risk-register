"""`brg lint`: check a register and print the findings."""

import logging
from pathlib import Path

import typer

from bearing_register.lint.report import render
from bearing_register.lint.runner import exit_status, lint

log = logging.getLogger(__name__)


def run(root: Path | None) -> int:
    """Lint `root` (default: the current folder, never found by walking up). Returns the exit code.

    Raises `RegisterFsError` when the register folder can't be opened.
    """
    result = lint(root if root is not None else Path.cwd())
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
