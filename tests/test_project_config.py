import re
import tomllib
from pathlib import Path

from bearing_register.scaffold import VERSION_PATTERN

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT_TEXT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
PYPROJECT = tomllib.loads(PYPROJECT_TEXT)


def tool_uv_head() -> tuple[list[str], str]:
    """The lines between the [tool.uv] header and its first key, and that key's line."""
    lines = PYPROJECT_TEXT.splitlines()
    start = lines.index("[tool.uv]") + 1
    between: list[str] = []
    for line in lines[start:]:
        if line.strip() and not line.lstrip().startswith("#"):
            return between, line
        between.append(line)
    raise AssertionError("[tool.uv] has no key")


def test_exclude_newer_pilot_and_python_version() -> None:
    assert PYPROJECT["tool"]["uv"]["exclude-newer"] == "7 days"
    assert PYPROJECT["project"]["requires-python"] == ">=3.14"


def test_exclude_newer_is_the_first_key_under_tool_uv() -> None:
    _, first_key = tool_uv_head()
    assert first_key == 'exclude-newer = "7 days"'


def test_no_bracket_between_the_tool_uv_header_and_exclude_newer() -> None:
    # Semgrep reads the table only up to the first bracket.
    between, _ = tool_uv_head()
    assert not any("[" in line or "]" in line for line in between)


def test_lock_records_the_seven_day_span() -> None:
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    assert 'exclude-newer-span = "P7D"' in lock.splitlines()


def test_mypy_is_strict_on_the_package() -> None:
    assert PYPROJECT["tool"]["mypy"]["strict"] is True
    assert PYPROJECT["tool"]["mypy"]["files"] == ["src/bearing_register"]


def test_coverage_floor_is_at_least_85_percent_on_the_package() -> None:
    addopts = PYPROJECT["tool"]["pytest"]["ini_options"]["addopts"]
    assert "--cov=bearing_register" in addopts
    floor = int(addopts.split("--cov-fail-under=")[1].split()[0])
    assert floor >= 85


def test_ruff_matches_the_baseline_block() -> None:
    # REPO-03: dropping a rule family (for example S) must fail a test, not only weaken lint.
    ruff = PYPROJECT["tool"]["ruff"]
    assert ruff["line-length"] == 100
    assert ruff["target-version"] == "py314"
    assert ruff["lint"]["select"] == ["E", "F", "W", "I", "B", "UP", "S", "SIM", "RUF", "T20"]
    assert ruff["lint"]["per-file-ignores"] == {"tests/**": ["S101"]}


def test_project_identity_licence_and_script() -> None:
    project = PYPROJECT["project"]
    assert project["name"] == "bearing-register"
    assert project["license"] == "Apache-2.0"
    assert project["scripts"] == {"brg": "bearing_register.cli:app"}


def test_exact_pins() -> None:
    pins = PYPROJECT["project"]["dependencies"] + PYPROJECT["dependency-groups"]["dev"]
    assert all("==" in pin for pin in pins)


def test_only_the_forkpty_warning_is_an_error() -> None:
    """A pty test in a multi-threaded xdist worker can deadlock in the forked child, so that one
    warning fails the test; no other DeprecationWarning is touched."""
    import warnings

    options = PYPROJECT["tool"]["pytest"]["ini_options"]
    assert len(options["filterwarnings"]) == 1
    action, message, category = options["filterwarnings"][0].split(":")
    assert (action, category) == ("error", "DeprecationWarning")
    forkpty = "This process is multi-threaded, use of forkpty() may lead to deadlocks in the child"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        warnings.filterwarnings(action, message=message, category=DeprecationWarning)
        try:
            warnings.warn(forkpty, DeprecationWarning, stacklevel=1)
        except DeprecationWarning:
            pass
        else:
            raise AssertionError("the forkpty warning is not an error")
        warnings.warn("another deprecation", DeprecationWarning, stacklevel=1)  # no error


def test_the_build_backend_is_pinned_exactly() -> None:
    requires = PYPROJECT["build-system"]["requires"]
    assert len(requires) == 1 and re.fullmatch(r"uv_build==\d+\.\d+\.\d+", requires[0])


def test_the_version_is_one_brg_init_can_pin_and_the_package_is_labelled_alpha() -> None:
    project = PYPROJECT["project"]
    assert re.fullmatch(VERSION_PATTERN, project["version"])
    classifiers = project["classifiers"]
    assert "Development Status :: 3 - Alpha" in classifiers
    assert "Programming Language :: Python :: 3.14" in classifiers
    assert not [c for c in classifiers if c.startswith("License ::")]
    assert project["readme"] == "docs/pypi.md"
    assert project["keywords"]
