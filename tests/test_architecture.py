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


def test_no_module_outside_registerfs_does_file_io() -> None:
    offenders = {
        path.relative_to(SRC).as_posix(): calls
        for path in SRC.rglob("*.py")
        if path != REGISTERFS and (calls := forbidden_io_calls(path.read_text(encoding="utf-8")))
    }
    assert not offenders, f"file I/O outside registerfs.py: {offenders}"


def test_registerfs_itself_does_the_file_io() -> None:
    calls = set(forbidden_io_calls(REGISTERFS.read_text(encoding="utf-8")))
    assert {"open", "scandir", "unlink", "mkdir"} <= calls


@pytest.mark.parametrize("name", sorted(FORBIDDEN_IO_CALLS))
def test_the_io_check_catches_each_forbidden_call(name: str) -> None:
    assert forbidden_io_calls(f"x.{name}('a')") == [name]
    assert forbidden_io_calls(f"{name}('a')") == [name]


def test_the_io_check_ignores_other_calls() -> None:
    assert forbidden_io_calls("'a'.replace('b', 'c'); os.path.join('a'); print(opened)") == []
