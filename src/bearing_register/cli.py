"""The `brg` command line. The only place typed errors become a message and an exit code."""

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from bearing_register import __version__
from bearing_register.commands import edit as edit_command
from bearing_register.commands import evidence as evidence_command
from bearing_register.commands import explain as explain_command
from bearing_register.commands import init as init_command
from bearing_register.commands import lint as lint_command
from bearing_register.commands import new as new_command
from bearing_register.commands import renumber as renumber_command
from bearing_register.config import DEFAULT_LOG_LEVEL, load_settings
from bearing_register.errors import BearingRegisterError, PromptCancelledError
from bearing_register.logging_setup import configure_logging, new_request_id

app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="Bearing Register: an open-source, GRC-as-code risk register.",
)

evidence_app = typer.Typer(help="Work with evidence files.", no_args_is_help=True)
app.add_typer(evidence_app, name="evidence")

USAGE_ERROR = 2
# The person ended the questions (Ctrl-C or Ctrl-D): not a lint failure (1) or a usage error (2).
CANCELLED = 130


def print_version(show: bool) -> None:
    if show:
        typer.echo(__version__)
        raise typer.Exit


def _run(command: str, action: Callable[[], int]) -> NoReturn:
    """Run a command's action. A typed error becomes a plain message and the usage-error exit;
    a cancelled prompt exits 130."""
    try:
        # First at the default level: a bad BRG_LOG_LEVEL makes load_settings() raise, and with
        # no handler yet Python's last-resort handler would print the failure line.
        configure_logging(DEFAULT_LOG_LEVEL)
        configure_logging(load_settings().log_level)
        new_request_id()
        status = action()
    except BearingRegisterError as error:
        code = CANCELLED if isinstance(error, PromptCancelledError) else USAGE_ERROR
        message = str(error).removeprefix(".: ")
        typer.echo(f"brg {command}: {message}", err=True)
        logging.getLogger(__name__).error(
            "command_failed",
            extra={
                "command": command,
                "exit_code": code,
                "error_type": type(error).__name__,
            },
        )
        raise typer.Exit(code) from None
    raise typer.Exit(status)


@app.callback(invoke_without_command=True)
def main(
    context: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=print_version,
            is_eager=True,
            help="Print the package version and exit.",
        ),
    ] = False,
) -> None:
    """Bearing Register."""
    if context.invoked_subcommand is None:
        typer.echo(f"brg {__version__}: run `brg --help`")


@app.command()
def init(
    root: Annotated[
        Path | None,
        typer.Option(
            help="The folder to set up. Default: the current folder (never searched for)."
        ),
    ] = None,
    default_branch: Annotated[
        str | None,
        typer.Option(
            help="The default branch's name. Default: the remote's HEAD; brg asks if there is none."
        ),
    ] = None,
) -> None:
    """Set up an empty register and its GitHub workflow, CODEOWNERS and pull request template."""
    _run("init", lambda: init_command.run(root, default_branch))


@app.command()
def new(
    root: Annotated[
        Path | None,
        typer.Option(help="The register folder. Default: the current folder (never searched for)."),
    ] = None,
    default_branch: Annotated[
        str | None,
        typer.Option(
            help="The default branch's name, which brg never writes to. Default: the remote's "
            "HEAD, then the default_branch in bearing.yaml."
        ),
    ] = None,
) -> None:
    """Add a risk, an issue or a finding. Refuses on the default branch: create a branch first."""
    # The clock is read here, once, so nothing below it depends on the time (core/ never does).
    _run("new", lambda: new_command.run(root, date.today(), default_branch))


@app.command()
def edit(
    record_id: Annotated[str, typer.Argument(help="The record's ID, for example R-0042.")],
    root: Annotated[
        Path | None,
        typer.Option(help="The register folder. Default: the current folder (never searched for)."),
    ] = None,
    default_branch: Annotated[
        str | None,
        typer.Option(
            help="The default branch's name, which brg never writes to. Default: the remote's "
            "HEAD, then the default_branch in bearing.yaml."
        ),
    ] = None,
) -> None:
    """Add the fields a record's next status needs. Refuses on the default branch."""
    _run("edit", lambda: edit_command.run(root, record_id, default_branch))


@app.command()
def renumber(
    record_id: Annotated[str, typer.Argument(help="The record's ID, for example R-0042.")],
    root: Annotated[
        Path | None,
        typer.Option(help="The register folder. Default: the current folder (never searched for)."),
    ] = None,
    default_branch: Annotated[
        str | None,
        typer.Option(
            help="The default branch's name, which brg never writes to. Default: the remote's "
            "HEAD, then the default_branch in bearing.yaml."
        ),
    ] = None,
) -> None:
    """Give a record on this branch the next free ID and update every reference to it."""
    _run("renumber", lambda: renumber_command.run(root, record_id, default_branch))


@app.command()
def lint(
    root: Annotated[
        Path | None,
        typer.Option(help="The register folder. Default: the current folder (never searched for)."),
    ] = None,
    default_branch: Annotated[
        str | None,
        typer.Option(
            help="The default branch to compare with. Default: the remote's HEAD, then the "
            "default_branch in bearing.yaml."
        ),
    ] = None,
    require_baseline: Annotated[
        bool,
        typer.Option(
            "--require-baseline",
            help="Fail, not warn, when the default branch can't be read.",
        ),
    ] = False,
) -> None:
    """Check the register: schema, file names and rules. Exit 1 if any error is found."""
    _run("lint", lambda: lint_command.run(root, default_branch, require_baseline))


@app.command()
def explain(
    code: Annotated[
        str | None, typer.Argument(help="A rule code, such as BRG-E108 or e108.")
    ] = None,
    list_rules: Annotated[bool, typer.Option("--list", help="List every rule.")] = False,
) -> None:
    """Show a lint rule, why it exists and a passing and a failing example."""
    _run("explain", lambda: explain_command.run(code, list_rules))


@evidence_app.command("hash")
def evidence_hash(
    file: Annotated[Path, typer.Argument(help="The evidence file to hash.")],
) -> None:
    """Print a file's SHA-256 in lowercase hex, and nothing else. The file isn't stored.

    A symlink you name is followed.

    The hash proves only that a file matches the one hashed.

    Record in the evidence entry who collected the file and where the hashed copy is kept.
    """
    _run("evidence hash", lambda: evidence_command.run(file))
