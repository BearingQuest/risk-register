"""core/ is pure (it imports only the standard library and bearing_register itself), and all
register file I/O stays in registerfs.py."""

import ast
import inspect
import sys
import typing
from collections.abc import Sequence
from pathlib import Path

import pytest

from bearing_register.registerfs import RegisterFs, Rewrite
from bearing_register.scaffold import Rendered
from bearing_register.yamlio.emitter import Emitted

CORE = Path(__file__).resolve().parents[1] / "src/bearing_register/core"
# core may use the shared error types and its own package, nothing else here.
ALLOWED_PACKAGE_IMPORTS = ("bearing_register.core", "bearing_register.errors")


def imported_modules(path: Path) -> list[str]:
    modules: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative import"
            assert node.module
            modules.append(node.module)
    return modules


def test_core_has_python_files() -> None:
    assert list(CORE.glob("*.py"))


def test_core_imports_only_the_standard_library_and_its_own_package() -> None:
    for path in CORE.rglob("*.py"):
        for module in imported_modules(path):
            top = module.split(".")[0]
            if top in sys.stdlib_module_names:
                continue
            assert module in ALLOWED_PACKAGE_IMPORTS or module.startswith(
                "bearing_register.core"
            ), f"{path.name} imports {module}"


def test_core_does_no_io_and_imports_no_infrastructure() -> None:
    banned = {
        "os",
        "sys",
        "subprocess",
        "socket",
        "pathlib",
        "logging",
        "typer",
        "pydantic_settings",
    }
    for path in CORE.rglob("*.py"):
        assert not banned & {m.split(".")[0] for m in imported_modules(path)}, path.name
        assert "bearing_register.config" not in imported_modules(path), path.name
        assert "bearing_register.logging_setup" not in imported_modules(path), path.name
        assert "bearing_register.cli" not in imported_modules(path), path.name


# All register file I/O goes through registerfs.py (AGENTS.md). The check is by call name,
# so `.open(` also catches os.open, Path.open and io.open. `replace` and `remove` aren't
# listed because str.replace and list.remove would be false positives.
SRC = Path(__file__).resolve().parents[1] / "src/bearing_register"
REGISTERFS = SRC / "registerfs.py"
# The one other module that reads a file: packaged data, through importlib.resources, with a
# fixed allow-list of names. It may call `read_bytes` and nothing else on the forbidden list.
DATA_READER = SRC / "data" / "__init__.py"
DATA_READER_ALLOWED_CALLS = frozenset({"read_bytes"})
FORBIDDEN_IO_CALLS = frozenset(
    {
        "open",
        "read_bytes",
        "read_text",
        "write_bytes",
        "write_text",
        "fdopen",
        "scandir",
        "listdir",
        "iterdir",
        "unlink",
        "mkdir",
        "rename",
        "rmdir",
    }
)


# The one function outside registerfs.py that opens a file: `brg evidence hash` reads a file the
# user names, which is not a register file and may be a symlink. (module, function) -> the call
# names allowed in that function and nowhere else in the module.
EVIDENCE_READER = SRC / "commands" / "evidence.py"
SINGLE_FUNCTION_IO: dict[Path, dict[str, frozenset[str]]] = {
    EVIDENCE_READER: {"sha256_hex": frozenset({"open"})}
}


def io_sites(source: str) -> list[tuple[str, str | None]]:
    """File I/O calls in `source` as (call name, innermost enclosing function or None)."""
    found: list[tuple[str, str | None]] = []

    def visit(node: ast.AST, function: str | None) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            function = node.name
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name in FORBIDDEN_IO_CALLS:
                found.append((name, function))
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(ast.parse(source), None)
    return found


def forbidden_io_calls(source: str) -> list[str]:
    """Names of file I/O calls in `source`, such as open(), os.open() or path.read_text()."""
    return [name for name, _ in io_sites(source)]


def unexempted_io_calls(
    source: str,
    *,
    is_data_reader: bool,
    allowed_in: dict[str, frozenset[str]] | None = None,
) -> list[str]:
    """File I/O calls in `source`, minus the data reader's `read_bytes` if it is that module and
    the calls `allowed_in` names for the function they are in (and for no other)."""
    allowed_in = allowed_in or {}
    calls = [
        name
        for name, function in io_sites(source)
        if function is None or name not in allowed_in.get(function, frozenset())
    ]
    if is_data_reader:
        calls = [call for call in calls if call not in DATA_READER_ALLOWED_CALLS]
    return calls


def io_offenders() -> dict[str, list[str]]:
    """File I/O calls outside registerfs.py, apart from the data reader's `read_bytes` and the
    evidence reader's one `open`."""
    offenders: dict[str, list[str]] = {}
    for path in SRC.rglob("*.py"):
        if path == REGISTERFS:
            continue
        calls = unexempted_io_calls(
            path.read_text(encoding="utf-8"),
            is_data_reader=path == DATA_READER,
            allowed_in=SINGLE_FUNCTION_IO.get(path),
        )
        if calls:
            offenders[path.relative_to(SRC).as_posix()] = calls
    return offenders


def test_no_module_outside_registerfs_does_file_io() -> None:
    offenders = io_offenders()
    assert not offenders, f"file I/O outside registerfs.py: {offenders}"


def test_the_data_reader_is_the_only_other_module_that_reads_a_file() -> None:
    assert DATA_READER.is_file()
    assert {"read_bytes"} == DATA_READER_ALLOWED_CALLS
    for path in SRC.rglob("*.py"):
        if path in (REGISTERFS, DATA_READER):
            continue
        source = path.read_text(encoding="utf-8")
        exempt = SINGLE_FUNCTION_IO.get(path)
        assert not unexempted_io_calls(source, is_data_reader=False, allowed_in=exempt), path.name
    assert "read_bytes" in forbidden_io_calls(DATA_READER.read_text(encoding="utf-8"))
    assert any(module.startswith("importlib") for module in imported_modules(DATA_READER))


def test_the_data_reader_reads_only_names_in_a_constant_allow_list() -> None:
    tree = ast.parse(DATA_READER.read_text(encoding="utf-8"))
    allow_lists = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "DATA_FILES" for t in node.targets)
    ]
    assert len(allow_lists) == 1
    assert isinstance(allow_lists[0].value, ast.Tuple)
    assert all(
        isinstance(item, ast.Constant) and isinstance(item.value, str)
        for item in allow_lists[0].value.elts
    )


@pytest.mark.parametrize("name", sorted(FORBIDDEN_IO_CALLS - DATA_READER_ALLOWED_CALLS))
def test_any_other_file_call_in_the_data_reader_still_fails(name: str) -> None:
    assert unexempted_io_calls(f"x.{name}('a')", is_data_reader=True) == [name]


def test_read_bytes_is_allowed_in_the_data_reader_and_nowhere_else() -> None:
    source = "files('p').joinpath('n').read_bytes()"
    assert unexempted_io_calls(source, is_data_reader=True) == []
    assert unexempted_io_calls(source, is_data_reader=False) == ["read_bytes"]


def test_the_evidence_reader_may_open_a_file_in_exactly_one_function() -> None:
    assert {EVIDENCE_READER: {"sha256_hex": frozenset({"open"})}} == SINGLE_FUNCTION_IO
    sites = io_sites(EVIDENCE_READER.read_text(encoding="utf-8"))
    assert sites == [("open", "sha256_hex")], "the exemption is stale or the reader grew"


@pytest.mark.parametrize(
    ("source", "flagged"),
    [
        ("def sha256_hex(p):\n    os.open(p, 0)", []),
        ("def other(p):\n    os.open(p, 0)", ["open"]),
        ("os.open('x', 0)", ["open"]),
        ("def sha256_hex(p):\n    p.read_bytes()", ["read_bytes"]),
        ("def sha256_hex(p):\n    open(p)\n    p.write_text('x')", ["write_text"]),
        ("def sha256_hex(p):\n    def inner():\n        os.open(p, 0)", ["open"]),
        ("class K:\n    def other(self):\n        os.open('x', 0)", ["open"]),
    ],
)
def test_the_exemption_covers_open_in_that_function_and_nothing_else(
    source: str, flagged: list[str]
) -> None:
    allowed = SINGLE_FUNCTION_IO[EVIDENCE_READER]
    assert unexempted_io_calls(source, is_data_reader=False, allowed_in=allowed) == flagged


def test_the_exemption_does_not_reach_another_module() -> None:
    source = "def sha256_hex(p):\n    os.open(p, 0)"
    assert unexempted_io_calls(source, is_data_reader=False) == ["open"]
    assert unexempted_io_calls(source, is_data_reader=True) == ["open"]


def test_registerfs_itself_does_the_file_io() -> None:
    calls = set(forbidden_io_calls(REGISTERFS.read_text(encoding="utf-8")))
    assert {"open", "scandir", "unlink", "mkdir"} <= calls


@pytest.mark.parametrize("name", sorted(FORBIDDEN_IO_CALLS))
def test_the_io_check_catches_each_forbidden_call(name: str) -> None:
    assert forbidden_io_calls(f"x.{name}('a')") == [name]
    assert forbidden_io_calls(f"{name}('a')") == [name]


def test_the_io_check_ignores_other_calls() -> None:
    assert forbidden_io_calls("'a'.replace('b', 'c'); os.path.join('a'); print(opened)") == []


# -- never fetching (R67) and one process starter ------------------------------------------------
# Nothing in src/ makes a network call or starts a process, by an import statement, by
# importlib.import_module or __import__ with a string, or (for a process) by an os or pty call.
# Two named exceptions, so a later milestone changes one line here and a reviewer sees it.
NETWORK_MODULES = (
    "socket",
    "ssl",
    "http",
    "urllib.request",
    "urllib3",
    "ftplib",
    "smtplib",
    "poplib",
    "imaplib",
    "telnetlib",
    "xmlrpc",
    "asyncio",
    "requests",
    "httpx",
    "aiohttp",
    "websockets",
)
PROCESS_MODULES = ("subprocess", "multiprocessing")
DYNAMIC_IMPORTS = frozenset({"import_module", "__import__"})
# src-relative path -> the network modules that file may import. Empty today: the Git host API
# calls of a later milestone go here, one named file each.
NETWORK_EXCEPTIONS: dict[str, frozenset[str]] = {}
# The one file that may start a process: it reads the git object database (tests/test_git.py).
PROCESS_STARTER = SRC / "git.py"
NOT_LITERAL = "<not a string literal>"


def is_under(module: str, names: tuple[str, ...]) -> bool:
    return any(module == name or module.startswith(f"{name}.") for name in names)


def referenced_modules(source: str) -> list[str]:
    """Every module a source imports, by statement or by a dynamic import with a string literal.
    A dynamic import with anything else gives NOT_LITERAL, which no file may do."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            found.append(module)
            found += [f"{module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name in DYNAMIC_IMPORTS:
                first = node.args[0] if node.args else None
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    found.append(first.value)
                else:
                    found.append(NOT_LITERAL)
    return found


def is_process_call(module: str, name: str) -> bool:
    if module == "os":
        return name in {"system", "popen", "posix_spawn", "posix_spawnp"} or name.startswith(
            ("exec", "spawn")
        )
    return module == "pty" and name == "spawn"


def process_calls(source: str) -> list[str]:
    """os.system, os.popen, os.exec*, os.spawn*, os.posix_spawn* and pty.spawn, called through the
    module or an alias of it, or imported by name from it."""
    tree = ast.parse(source)
    aliases: dict[str, str] = {}
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"os", "pty"}:
                    aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module in {"os", "pty"}:
            found += [
                f"{node.module}.{alias.name}"
                for alias in node.names
                if is_process_call(node.module, alias.name)
            ]
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in aliases
            and is_process_call(aliases[node.func.value.id], node.func.attr)
        ):
            found.append(f"{aliases[node.func.value.id]}.{node.func.attr}")
    return found


def network_offences(source: str, allowed: frozenset[str] = frozenset()) -> list[str]:
    return [
        module
        for module in referenced_modules(source)
        if module == NOT_LITERAL
        or (is_under(module, NETWORK_MODULES) and not is_under(module, tuple(allowed)))
    ]


def process_offences(source: str) -> list[str]:
    modules = [m for m in referenced_modules(source) if is_under(m, PROCESS_MODULES)]
    return [*modules, *process_calls(source)]


def src_sources() -> dict[str, str]:
    return {
        path.relative_to(SRC).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(SRC.rglob("*.py"))
    }


def test_nothing_in_src_imports_a_network_module() -> None:
    offenders = {
        name: found
        for name, source in src_sources().items()
        if (found := network_offences(source, NETWORK_EXCEPTIONS.get(name, frozenset())))
    }
    assert not offenders, f"network access in src/: {offenders}"


def test_nothing_in_src_starts_a_process_except_the_named_file() -> None:
    offenders = {
        name: found
        for name, source in src_sources().items()
        if (SRC / name) != PROCESS_STARTER and (found := process_offences(source))
    }
    assert not offenders, f"a process started in src/ outside git.py: {offenders}"


def test_the_scan_really_reads_the_package() -> None:
    sources = src_sources()
    assert "core/links.py" in sources
    assert "urllib.parse" in referenced_modules(sources["core/links.py"])


def test_the_exceptions_are_named_and_the_network_list_is_empty_today() -> None:
    assert NETWORK_EXCEPTIONS == {}
    assert PROCESS_STARTER == SRC / "git.py"


def test_every_network_exception_names_a_file_that_still_imports_the_module() -> None:
    for name, modules in NETWORK_EXCEPTIONS.items():
        source = (SRC / name).read_text(encoding="utf-8")
        referenced = referenced_modules(source)
        for module in modules:
            assert any(is_under(found, (module,)) for found in referenced), (name, module)


def process_starter_is_stale(source: str) -> bool:
    return "subprocess" not in referenced_modules(source)


def test_the_process_starter_exception_fails_if_the_named_file_no_longer_uses_it() -> None:
    if PROCESS_STARTER.exists():
        assert not process_starter_is_stale(PROCESS_STARTER.read_text(encoding="utf-8"))
    assert not process_starter_is_stale("import subprocess\nsubprocess.run(['git'])")
    assert process_starter_is_stale("import os\nprint(os.getcwd())")
    assert process_starter_is_stale("")


@pytest.mark.parametrize(
    "source",
    [
        "import socket",
        "import socket as s",
        "import ssl",
        "import http",
        "import http.client",
        "from http import client",
        "from http.client import HTTPSConnection",
        "import urllib.request",
        "import urllib.request as r",
        "from urllib import request",
        "from urllib.request import urlopen",
        "import urllib3",
        "import ftplib",
        "import smtplib",
        "import poplib",
        "import imaplib",
        "import telnetlib",
        "import xmlrpc.client",
        "import asyncio",
        "from asyncio import streams",
        "import requests",
        "import httpx",
        "import aiohttp",
        "import websockets",
        "import importlib\nimportlib.import_module('socket')",
        "from importlib import import_module\nimport_module('http.client')",
        "__import__('ssl')",
        "import importlib\nimportlib.import_module(name)",
        "__import__(name)",
        "def f():\n    import socket",
    ],
)
def test_a_network_import_in_any_form_is_refused(source: str) -> None:
    assert network_offences(source)


@pytest.mark.parametrize(
    "source",
    [
        "import urllib.parse",
        "from urllib.parse import urlsplit",
        "from urllib import parse",
        "from importlib import resources",
        "import importlib\nimportlib.import_module('json')",
        "import json, os, sys",
        "from http_utils import x",
        "import sockets_are_fine",
        "x = 'import socket'",
        "# import socket",
    ],
)
def test_other_imports_pass_the_network_ban(source: str) -> None:
    assert network_offences(source) == []


def test_a_named_exception_allows_its_module_and_nothing_else() -> None:
    allowed = frozenset({"http.client"})
    assert network_offences("import http.client", allowed) == []
    assert network_offences("from http.client import HTTPSConnection", allowed) == []
    assert network_offences("import http.server", allowed) == ["http.server"]
    assert network_offences("import socket", allowed) == ["socket"]
    assert network_offences("import importlib\nimportlib.import_module(name)", allowed)


@pytest.mark.parametrize(
    "source",
    [
        "import subprocess",
        "import subprocess as sp",
        "from subprocess import run",
        "from subprocess import run as r",
        "import multiprocessing",
        "from multiprocessing import Process",
        "import os\nos.system('x')",
        "import os\nos.popen('x')",
        "import os\nos.execv('/bin/sh', [])",
        "import os\nos.execvp('sh', [])",
        "import os\nos.spawnl(0, 'sh')",
        "import os\nos.spawnvpe(0, 'sh', [], {})",
        "import os\nos.posix_spawn('sh', [], {})",
        "import os as o\no.system('x')",
        "from os import system",
        "from os import popen as p",
        "from os import execv",
        "import pty\npty.spawn('sh')",
        "import pty as p\np.spawn('sh')",
        "from pty import spawn",
        "import importlib\nimportlib.import_module('subprocess')",
        "__import__('subprocess')",
        "def f():\n    import subprocess",
    ],
)
def test_starting_a_process_in_any_form_is_refused(source: str) -> None:
    assert process_offences(source)


@pytest.mark.parametrize(
    "source",
    [
        "import os\nos.getcwd()",
        "import os\nos.path.join('a', 'b')",
        "import os\nos.environ.get('X')",
        "from os import path",
        "import pty",
        "x = 'subprocess.run'",
        "class C:\n    def system(self): ...\nC().system()",
        "import shlex\nshlex.split('a b')",
    ],
)
def test_other_calls_pass_the_process_ban(source: str) -> None:
    assert process_offences(source) == []


def test_the_process_exception_is_one_file_and_no_other() -> None:
    assert PROCESS_STARTER.name == "git.py"
    assert PROCESS_STARTER.parent == SRC
    other = SRC / "commands" / "git.py"
    assert other != PROCESS_STARTER


# brg writes record and config files only through yamlio/emitter.py (AGENTS.md), enforced by type.
# `emit` returns an `Emitted`, only `emit` can make one, and `RegisterFs`'s writers take nothing
# else. Three tests: no module but the loader imports PyYAML (so nothing can use its dump); every
# writer's `data` parameter is annotated `Emitted` (mypy then refuses bytes at a call); and nothing
# in src/ outside the emitter constructs an `Emitted` or names its token. A guardrail, not a
# guarantee: Python can't stop a determined caller, and the runtime `isinstance` check in
# registerfs.py is the fourth layer, for callers mypy doesn't see (tests/test_registerfs.py).
# The text files `brg init` writes (the workflow, CODEOWNERS, the pull request template) are not
# models, so they have a twin: `scaffold.render_*` returns a `Rendered`, only those functions make
# one, and the writer for them takes nothing else. The same three tests apply to it.
YAML_READER = "yamlio/loader.py"
EMITTER_FILE = "yamlio/emitter.py"
EMITTED = "Emitted"
GUARD_NAME = "_TOKEN"
SCAFFOLD_FILE = "scaffold.py"
RENDERED = "Rendered"
RENDER_GUARD_NAME = "_RENDER_TOKEN"
# The one type each public writer takes as `data`.
WRITER_TYPES = {
    "create_record": Emitted,
    "replace_record": Emitted,
    "create_config": Emitted,
    "create_scaffold_file": Rendered,
}


def yaml_imports(source: str) -> list[str]:
    return [module for module in referenced_modules(source) if is_under(module, ("yaml",))]


def names_class(node: ast.AST, class_name: str) -> bool:
    """True for a plain `class_name` and for `module.class_name`."""
    return (isinstance(node, ast.Name) and node.id == class_name) or (
        isinstance(node, ast.Attribute) and node.attr == class_name
    )


def stray_uses(source: str, class_name: str, guard_name: str) -> list[str]:
    """Ways a module could make a `class_name` or get at its token: a call of the class, any
    mention of the guard name (name, attribute or import), and a `__new__` call that has the class
    as an argument or as the receiver. An annotation or `isinstance(x, class_name)` is not one; nor
    is the `__new__` of any other class."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name == class_name:
                found.append(f"call of {class_name}")
            if name == "__new__" and (
                any(names_class(arg, class_name) for arg in node.args)
                or (isinstance(func, ast.Attribute) and names_class(func.value, class_name))
            ):
                found.append(f"__new__ of {class_name}")
        elif (
            (isinstance(node, ast.Name) and node.id == guard_name)
            or (isinstance(node, ast.Attribute) and node.attr == guard_name)
            or (isinstance(node, ast.alias) and node.name.split(".")[-1] == guard_name)
        ):
            found.append("the token")
    return found


def stray_emitted_uses(source: str) -> list[str]:
    return stray_uses(source, EMITTED, GUARD_NAME)


def stray_rendered_uses(source: str) -> list[str]:
    return stray_uses(source, RENDERED, RENDER_GUARD_NAME)


def data_annotations(cls: type) -> dict[str, object]:
    """The resolved annotation of the `data` parameter of each public method that has one."""
    return {
        name: typing.get_type_hints(member).get("data")
        for name, member in inspect.getmembers(cls, inspect.isfunction)
        if not name.startswith("_") and "data" in inspect.signature(member).parameters
    }


def test_only_the_loader_imports_pyyaml() -> None:
    offenders = {
        name: modules
        for name, source in src_sources().items()
        if name != YAML_READER and (modules := yaml_imports(source))
    }
    assert not offenders, f"PyYAML outside the loader: {offenders}"
    assert yaml_imports(src_sources()[YAML_READER])


def test_every_register_writer_takes_the_one_type_it_should() -> None:
    """Every public method with a `data` parameter is in the table, with its type: a new writer
    must be added here, which is the review of what it accepts."""
    assert data_annotations(RegisterFs) == WRITER_TYPES


def test_the_new_register_writer_takes_emitted_and_rendered_lists_and_no_data_parameter() -> None:
    hints = typing.get_type_hints(RegisterFs.create_new_register)
    assert hints["configs"] == Sequence[tuple[str, Emitted]]
    assert hints["texts"] == Sequence[tuple[str, Rendered]]
    assert "data" not in inspect.signature(RegisterFs.create_new_register).parameters


def test_the_renumber_writer_takes_rewrites_that_hold_an_emitted_and_no_data_parameter() -> None:
    hints = typing.get_type_hints(RegisterFs.renumber_record)
    assert hints["old"] is Rewrite
    assert hints["rewrites"] == Sequence[Rewrite]
    assert typing.get_type_hints(Rewrite)["data"] is Emitted
    assert "data" not in inspect.signature(RegisterFs.renumber_record).parameters


def test_the_signature_check_fails_for_a_writer_typed_bytes() -> None:
    class Loose:
        def write(self, data: bytes) -> None: ...

        def read(self, name: str) -> bytes: ...

    assert data_annotations(Loose) == {"write": bytes}


def test_nothing_in_src_outside_the_emitter_makes_an_emitted_or_names_the_token() -> None:
    offenders = {
        name: uses
        for name, source in src_sources().items()
        if name != EMITTER_FILE and (uses := stray_emitted_uses(source))
    }
    assert not offenders, f"an Emitted made outside the emitter: {offenders}"


def test_nothing_in_src_outside_scaffold_makes_a_rendered_or_names_its_token() -> None:
    offenders = {
        name: uses
        for name, source in src_sources().items()
        if name != SCAFFOLD_FILE and (uses := stray_rendered_uses(source))
    }
    assert not offenders, f"a Rendered made outside scaffold.py: {offenders}"


def test_scaffold_itself_is_what_the_scan_would_flag() -> None:
    assert set(stray_rendered_uses(src_sources()[SCAFFOLD_FILE])) == {
        "the token",
        "call of Rendered",
    }


def test_the_two_guards_do_not_share_a_name() -> None:
    """Each scan flags its own token in every other module, so the two names must differ."""
    assert GUARD_NAME != RENDER_GUARD_NAME
    assert stray_emitted_uses(src_sources()[SCAFFOLD_FILE]) == []
    assert stray_rendered_uses(src_sources()[EMITTER_FILE]) == []


def test_the_emitter_itself_is_what_the_scan_would_flag() -> None:
    assert set(stray_emitted_uses(src_sources()[EMITTER_FILE])) == {"the token", "call of Emitted"}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("Emitted(b'', None)\n", "call of Emitted"),
        ("emitter.Emitted(b'', None)\n", "call of Emitted"),
        ("from bearing_register.yamlio.emitter import _TOKEN\n", "the token"),
        ("from bearing_register.yamlio import emitter\nemitter._TOKEN\n", "the token"),
        ("from bearing_register.yamlio.emitter import _TOKEN as t\n", "the token"),
        ("object.__new__(Emitted)\n", "__new__ of Emitted"),
        ("cls.__new__(Emitted)\n", "__new__ of Emitted"),
        ("object.__new__(emitter.Emitted)\n", "__new__ of Emitted"),
        ("Emitted.__new__(Emitted)\n", "__new__ of Emitted"),
        ("emitter.Emitted.__new__(cls)\n", "__new__ of Emitted"),
    ],
)
def test_a_stray_emitted_in_any_form_is_found(source: str, expected: str) -> None:
    assert expected in stray_emitted_uses(source)


@pytest.mark.parametrize(
    "source",
    [
        "def write(self, data: Emitted) -> None: ...\n",
        "from bearing_register.yamlio.emitter import Emitted\nisinstance(x, Emitted)\n",
        "object.__new__(Other)\n",
        "Other.__new__(Other)\n",
        "super().__new__(cls)\n",
        "cls.__new__(cls, 1)\n",
        "x = Emitter(data)\n",
    ],
)
def test_other_uses_pass_the_emitted_scan(source: str) -> None:
    assert stray_emitted_uses(source) == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("Rendered('', None)\n", "call of Rendered"),
        ("scaffold.Rendered('', None)\n", "call of Rendered"),
        ("from bearing_register.scaffold import _RENDER_TOKEN\n", "the token"),
        ("from bearing_register import scaffold\nscaffold._RENDER_TOKEN\n", "the token"),
        ("object.__new__(Rendered)\n", "__new__ of Rendered"),
        ("Rendered.__new__(Rendered)\n", "__new__ of Rendered"),
    ],
)
def test_a_stray_rendered_in_any_form_is_found(source: str, expected: str) -> None:
    assert expected in stray_rendered_uses(source)


@pytest.mark.parametrize(
    "source",
    [
        "def write(self, data: Rendered) -> None: ...\n",
        "isinstance(x, Rendered)\n",
        "object.__new__(Other)\n",
        "x = Renderer(data)\n",
    ],
)
def test_other_uses_pass_the_rendered_scan(source: str) -> None:
    assert stray_rendered_uses(source) == []


@pytest.mark.parametrize(
    "source",
    [
        "import yaml\n",
        "import yaml.dumper\n",
        "from yaml import safe_dump\n",
        "import importlib\nimportlib.import_module('yaml')\n",
    ],
)
def test_a_pyyaml_import_in_any_form_is_found(source: str) -> None:
    assert yaml_imports(source)


def test_other_imports_are_not_pyyaml() -> None:
    assert yaml_imports("import json\nfrom bearing_register.yamlio import loader\n") == []
