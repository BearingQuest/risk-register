"""A mutant, and how a mutants file is read."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Mutant:
    """One change: `old` (which must occur exactly once in `source`) becomes `new`.

    `source` and every entry of `tests` are paths relative to the repository root.
    """

    name: str
    source: str
    old: str
    new: str
    tests: tuple[str, ...]


def load_mutants(path: Path) -> list[Mutant]:
    """The `MUTANTS` list of the Python file at `path`; ValueError if it is not a list of Mutant."""
    if not path.is_file():
        raise ValueError(f"{path}: no such file")
    spec = importlib.util.spec_from_file_location(f"_mutants_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"{path}: not a Python file")
    module = importlib.util.module_from_spec(spec)
    keep = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # reading a list of mutants writes nothing to the tree
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    mutants = getattr(module, "MUTANTS", None)
    if not isinstance(mutants, list) or not mutants:
        raise ValueError(f"{path}: MUTANTS must be a non-empty list")
    if not all(isinstance(m, Mutant) for m in mutants):
        raise ValueError(f"{path}: every entry of MUTANTS must be a Mutant")
    return mutants
