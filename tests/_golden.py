"""Golden files for the lint rules: the one place they are read or regenerated."""

from pathlib import Path

import pytest

from bearing_register.lint.registry import Example

GOLDEN = Path(__file__).parent / "golden" / "lint"


def write_register(root: Path, files: Example) -> Path:
    """Write an example register under `root` (a tmp_path), never into the repo tree."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def check_golden(request: pytest.FixtureRequest, code: str, output: str) -> None:
    """Fail when `output` differs from tests/golden/lint/<code>.txt; `--update-golden` rewrites."""
    path = GOLDEN / f"{code}.txt"
    if request.config.getoption("--update-golden"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(output + "\n", encoding="utf-8")
    assert path.read_text(encoding="utf-8") == output + "\n", (
        f"{path.name} drifted; review it, then run pytest --update-golden"
    )
