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


def forbidden_io_calls(source: str) -> list[str]:
    """Names of file I/O calls in `source`, such as open(), os.open() or path.read_text()."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if name in FORBIDDEN_IO_CALLS:
            found.append(name)
    return found


def unexempted_io_calls(source: str, *, is_data_reader: bool) -> list[str]:
    """File I/O calls in `source`, minus the data reader's `read_bytes` if it is that module."""
    calls = forbidden_io_calls(source)
    if is_data_reader:
        calls = [call for call in calls if call not in DATA_READER_ALLOWED_CALLS]
    return calls


def io_offenders() -> dict[str, list[str]]:
    """File I/O calls outside registerfs.py, apart from the data reader's `read_bytes`."""
    offenders: dict[str, list[str]] = {}
    for path in SRC.rglob("*.py"):
        if path == REGISTERFS:
            continue
        calls = unexempted_io_calls(
            path.read_text(encoding="utf-8"), is_data_reader=path == DATA_READER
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
        assert not forbidden_io_calls(path.read_text(encoding="utf-8")), path.name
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


def test_registerfs_itself_does_the_file_io() -> None:
    calls = set(forbidden_io_calls(REGISTERFS.read_text(encoding="utf-8")))
    assert {"open", "scandir", "unlink", "mkdir"} <= calls


@pytest.mark.parametrize("name", sorted(FORBIDDEN_IO_CALLS))
def test_the_io_check_catches_each_forbidden_call(name: str) -> None:
    assert forbidden_io_calls(f"x.{name}('a')") == [name]
    assert forbidden_io_calls(f"{name}('a')") == [name]


def test_the_io_check_ignores_other_calls() -> None:
    assert forbidden_io_calls("'a'.replace('b', 'c'); os.path.join('a'); print(opened)") == []
