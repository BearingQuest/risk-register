"""Run one `run:` step of a workflow for real, in a temporary folder, with stub tools.

The release and PyPI workflows hold their decisions (the tag check, the pre-release flag, the
digest check) in `run:` scripts. A test that only reads the YAML would pass a script that is wrong,
so these tests extract the step's script, run it in bash as GitHub does (`bash -e`), and look at
what happened. `gh` is a stub that records its arguments and prints what the test says; `python3`
is this interpreter; `sha256sum` is a small Python tool, because macOS has none.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml
from _proc import run

SEPARATOR = "\x1f"

SHA256SUM = """#!{python}
import hashlib
import sys

args = [a for a in sys.argv[1:] if a != "--"]
if not args:
    print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest() + "  -")
for name in args:
    with open(name, "rb") as handle:
        print(hashlib.sha256(handle.read()).hexdigest() + "  " + name)
"""

GH = """#!{python}
import os
import sys

with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
    log.write("{separator}".join(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["release", "view"]:
    print(os.environ.get("GH_STUB_VIEW", "false false"))
if sys.argv[1:3] == ["attestation", "verify"] and os.environ.get("GH_FAIL_ON") in sys.argv:
    sys.exit(1)
"""

PYTHON3 = """#!/bin/sh
exec {python} "$@"
"""


def step_script(workflow: Path, job: str, name: str) -> str:
    """The `run:` text of the step with this name."""
    document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    for step in document["jobs"][job]["steps"]:
        if step.get("name") == name:
            return str(step["run"])
    raise AssertionError(f"{workflow.name}: no step {name!r} in job {job!r}")


def tools(folder: Path) -> Path:
    """A folder holding the stub tools, for the front of PATH."""
    folder.mkdir(exist_ok=True)
    for name, body in (
        ("sha256sum", SHA256SUM.format(python=sys.executable)),
        ("gh", GH.format(python=sys.executable, separator=SEPARATOR)),
        ("python3", PYTHON3.format(python=sys.executable)),
    ):
        path = folder / name
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return folder


def run_script(
    script: str, cwd: Path, bin_dir: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[Any]:
    """Run a step script with `bash -e`, with the stub tools first on PATH."""
    full = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(cwd),
        "GH_LOG": str(cwd / "gh.log"),
        **(env or {}),
    }
    return run(["bash", "-e", "-c", script], cwd=cwd, env=full, capture_output=True, text=True)


def gh_calls(cwd: Path) -> list[list[str]]:
    """Every `gh` call the stub saw, as argument lists."""
    log = cwd / "gh.log"
    if not log.exists():
        return []
    return [line.split(SEPARATOR) for line in log.read_text(encoding="utf-8").splitlines()]
