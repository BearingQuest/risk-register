"""Registers built once per pytest process and copied for each test.

`make_root`, `risk_at` and `collision` start 5 to 26 git processes (and up to three `brg` commands)
to build a register that is the same every time: the identity, the dates, the branch names and the
answers are fixed. Each is built here once, the long way, then every test gets its own copy of the
folder (`shutil.copytree`, symlinks kept; never a hard link, never `git clone`, which would add a
remote). A test never sees another test's changes:

- the only way to a template is `copy_of(name, tmp_path)`, which returns a new folder in the
  caller's `tmp_path`; no test is given the template's path;
- each template's digest (every name, mode and byte under it, `.git` included) is taken after it is
  built and checked again when the session ends, which fails the session if anything changed it;
- each pytest process, so each xdist worker, has its own store: nothing is shared between processes;
- they are built when collection finishes, before any test has run, so no monkeypatch, working
  directory or environment of a test can reach one (`conftest.py`).

The long way stays: every `build_*` function is what a test would otherwise call, and
`tests/test_templates.py` compares a copy with a register built that way.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import stat
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from types import ModuleType

Build = Callable[[Path], Path]  # builds `<holder>/reg`, committed, and returns that folder

REGISTRY: dict[str, Build] = {}
HELPERS: dict[int, tuple[str, ...]] = {}  # id of a helper function: the templates it copies
_helpers_alive: list[Callable[..., Path]] = []  # keeps those functions (and so their ids) alive
_active: Templates | None = None


def register(name: str, build: Build, *, used_by: Callable[..., Path]) -> None:
    """`used_by` is the helper a test calls; it copies the template `name`."""
    assert name not in REGISTRY, name
    REGISTRY[name] = build
    HELPERS[id(used_by)] = (*HELPERS.get(id(used_by), ()), name)
    _helpers_alive.append(used_by)


def needed_by(modules: Iterable[ModuleType]) -> set[str]:
    """The templates the helpers named in these modules copy."""
    return {name for m in modules for v in vars(m).values() for name in HELPERS.get(id(v), ())}


def digest(folder: Path) -> str:
    """Every path, mode and byte under `folder`, in a fixed order (not times, inodes or links)."""
    total = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        mode = stat.S_IMODE(path.lstat().st_mode)
        if path.is_symlink():
            total.update(f"L {name} {os.readlink(path)}\0".encode())
        elif path.is_dir():
            total.update(f"D {name} {mode:o}\0".encode())
        else:
            total.update(f"F {name} {mode:o} ".encode() + path.read_bytes() + b"\0")
    return total.hexdigest()


class Templates:
    """A store of templates in `folder`; only `copy_of` hands anything out."""

    def __init__(self, folder: Path, registry: Mapping[str, Build]) -> None:
        self._folder = folder
        self._registry = registry
        self._made: dict[str, tuple[Path, str]] = {}
        self.built: list[str] = []

    def _template(self, name: str) -> Path:
        if name not in self._made:
            holder = self._folder / name
            holder.mkdir()
            self.built.append(name)
            made = self._registry[name](holder)
            self._made[name] = (made, digest(made))
        return self._made[name][0]

    def copy_of(self, name: str, tmp_path: Path) -> Path:
        """`tmp_path / "reg"`: a new copy of the template `name`, built first if need be."""
        return shutil.copytree(self._template(name), tmp_path / "reg", symlinks=True)

    def untouched(self) -> list[str]:
        """The templates whose folder is no longer what was built."""
        return [name for name, (path, was) in self._made.items() if digest(path) != was]

    def discard(self) -> None:
        shutil.rmtree(self._folder, ignore_errors=True)

    def build(self, names: Iterable[str]) -> None:
        """Make these templates now, with the `bearing_register` logger as it was found: building
        runs `brg` commands in this process, and `configure_logging` replaces the handler."""
        logger = logging.getLogger("bearing_register")
        handlers, level, propagate, disabled = (
            logger.handlers[:],
            logger.level,
            logger.propagate,
            logger.disabled,
        )
        try:
            for name in sorted(names):
                self._template(name)
        finally:
            logger.handlers[:] = handlers
            logger.setLevel(level)
            logger.propagate = propagate
            logger.disabled = disabled


def install(templates: Templates | None) -> Templates | None:
    """Make `templates` the store `copy_of` uses (None: none); returns the one it replaces."""
    global _active
    previous, _active = _active, templates
    return previous


def copy_of(name: str, tmp_path: Path) -> Path:
    """A register for one test: a copy of the template `name`, or, with no store (a run outside
    pytest's collection), the register built the long way."""
    if _active is None:
        return REGISTRY[name](tmp_path)
    return _active.copy_of(name, tmp_path)
