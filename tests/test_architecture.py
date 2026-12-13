"""core/ is pure (it imports only the standard library and bearing_register itself), and all
register file I/O stays in registerfs.py."""

import ast
import sys
from pathlib import Path

import pytest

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
# so `.open(` also catches os.open, Path.open and io.open. `replace` and `rename` aren't
# listed because str.replace would be a false positive.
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
