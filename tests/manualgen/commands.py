"""`docs/manual/reference/commands.md`: every command, argument and option of the Typer app.

It reads the command tree and writes the page itself. It never asks Click or Rich to draw help,
so terminal width, colour and platform can't change a byte of the output.
"""

from collections.abc import Iterator
from typing import Any

import typer.main

from bearing_register.cli import app
from manualgen.text import cell, paragraphs

HEADER = """# Command reference

This page is generated from the `brg` command line by `make manual`. Don't edit it by hand.
Run `brg <command> --help` to see the same text in a terminal. For what each command asks and
prints, see the [how-to pages](../README.md#how-to). The exit codes are in the
[README](../../../README.md#commands).
"""

_TYPES = {"Path": "path", "str": "text", "int": "number", "bool": "flag"}


def _walk(command: Any, path: tuple[str, ...]) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Every subcommand below `command`, in the order the app registers them."""
    for name, sub in command.commands.items():
        yield (*path, name), sub
        if hasattr(sub, "commands"):
            yield from _walk(sub, (*path, name))


def _is_option(param: Any) -> bool:
    return param.opts and param.opts[0].startswith("-")


def _options(command: Any) -> list[Any]:
    return [p for p in command.params if _is_option(p) and not p.hidden]


def _arguments(command: Any) -> list[Any]:
    return [p for p in command.params if not _is_option(p) and not p.hidden]


def _names(param: Any) -> str:
    return ", ".join(f"`{name}`" for name in [*param.opts, *param.secondary_opts])


def _value(param: Any) -> str:
    if param.is_flag:
        return "no value"
    annotation = param.type_descriptor.annotation
    return _TYPES.get(getattr(annotation, "__name__", ""), "text")


def _default(param: Any) -> str:
    if param.is_flag:
        return "on" if param.default else "off"
    return "none" if param.default is None else f"`{param.default}`"


def _usage(path: tuple[str, ...], command: Any) -> str:
    words = ["brg", *path]
    if hasattr(command, "commands"):
        words.append("COMMAND")
    if _options(command):
        words.append("[OPTIONS]")
    for argument in _arguments(command):
        name = argument.name.upper()
        words.append(name if argument.required else f"[{name}]")
    return " ".join(words)


def _command_section(path: tuple[str, ...], command: Any) -> list[str]:
    lines = [f"## brg {' '.join(path)}", "", f"Usage: `{_usage(path, command)}`", ""]
    for paragraph in paragraphs(command.help or ""):
        lines += [paragraph, ""]
    if hasattr(command, "commands"):
        lines += ["Subcommands:", ""]
        lines += [f"- `brg {' '.join((*path, name))}`" for name in command.commands]
        lines.append("")
    arguments = _arguments(command)
    if arguments:
        lines += ["| Argument | Required | Description |", "| --- | --- | --- |"]
        lines += [
            f"| `{a.name.upper()}` | {'yes' if a.required else 'no'} | {cell(a.help or '')} |"
            for a in arguments
        ]
        lines.append("")
    options = _options(command)
    if options:
        lines += [
            "| Option | Value | Default | Description |",
            "| --- | --- | --- | --- |",
        ]
        lines += [
            f"| {_names(o)} | {_value(o)} | {_default(o)} | {cell(o.help or '')} |" for o in options
        ]
        lines.append("")
    return lines


def render() -> str:
    root = typer.main.get_command(app)
    lines = [HEADER, "## Before any command", ""]
    for paragraph in paragraphs(root.help or ""):
        lines += [paragraph, ""]
    lines += ["| Option | Value | Default | Description |", "| --- | --- | --- | --- |"]
    lines += [
        f"| {_names(o)} | {_value(o)} | {_default(o)} | {cell(o.help or '')} |"
        for o in _options(root)
    ]
    lines.append("")
    for path, command in _walk(root, ()):
        lines += _command_section(path, command)
    return "\n".join(lines).rstrip("\n") + "\n"
