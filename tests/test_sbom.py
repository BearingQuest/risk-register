"""R93, R118: the SBOM covers the runtime dependencies only, never the dev tools."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from _proc import run

ROOT = Path(__file__).resolve().parents[1]


def project() -> dict[str, object]:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def names(requirements: list[str]) -> set[str]:
    return {
        re.split(r"[=<>!~\[ ;]", entry, maxsplit=1)[0].lower().replace("_", "-")
        for entry in requirements
    }


def recipe() -> list[str]:
    lines = (ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("sbom:"))
    commands = []
    for line in lines[start + 1 :]:
        if not line.startswith("\t"):
            break
        commands.append(line.strip())
    return commands


def test_sbom_names_the_project_and_holds_its_runtime_dependencies_and_no_dev_package() -> None:
    result = run(
        [
            "uv",
            "export",
            "--locked",
            "--offline",
            "--format",
            "cyclonedx1.5",
            "--no-dev",
            "--preview-features",
            "sbom-export",
            "--quiet",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    sbom = json.loads(result.stdout)
    assert sbom["metadata"]["component"]["name"] == "bearing-register"
    components = {component["name"].lower().replace("_", "-") for component in sbom["components"]}
    data = project()
    runtime = names(data["project"]["dependencies"])  # type: ignore[index]
    dev = names(data["dependency-groups"]["dev"])  # type: ignore[index]
    assert runtime <= components
    assert not components & dev


def test_make_sbom_exports_the_runtime_dependencies_with_no_group_or_extra() -> None:
    commands = recipe()
    export = next(command for command in commands if command.startswith("uv export"))
    assert "--locked" in export and "--no-dev" in export
    assert "--format cyclonedx1.5" in export
    assert "--output-file build/sbom.cdx.json" in export
    for banned in ("--all-groups", "--group", "--all-extras", "--extra", "--dev"):
        assert banned not in export.split(), banned
    assert commands[0] == "mkdir -p build"
