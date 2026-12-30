"""R3: a refused command prints its message and, by default, nothing else on stderr."""

import json
import os
import sys
from pathlib import Path

import pytest
from _proc import run
from typer.testing import CliRunner

import bearing_register
from bearing_register.cli import app

# `brg lint` in a folder with no bearing.yaml is refused before anything is read.
REFUSAL = "brg lint: "
# `-I` ignores PYTHONPATH, so the child is told where the package under test is (a mutation run
# tests a scratch copy, not the installed tree).
SOURCE = str(Path(bearing_register.__file__).resolve().parents[1])
RUN_BRG = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); from bearing_register.cli import app; app()"
)


def brg_lint_in(folder: Path, level: str | None) -> tuple[int, str]:
    """`brg lint` as a real process, so no earlier test has configured the logger. Returns the exit
    code and stderr."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("BRG_")}
    if level is not None:
        env["BRG_LOG_LEVEL"] = level
    done = run(
        [sys.executable, "-I", "-c", RUN_BRG, SOURCE, "lint", "--root", str(folder)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=env,
        cwd=folder,
    )
    return done.returncode, done.stderr


def test_a_refused_command_at_the_default_level_prints_its_message_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BRG_LOG_LEVEL", raising=False)
    result = CliRunner().invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 2
    lines = result.stderr.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith(REFUSAL)
    assert "command_failed" not in result.stderr


def test_the_same_command_with_error_prints_the_message_then_one_command_failed_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BRG_LOG_LEVEL", "ERROR")
    result = CliRunner().invoke(app, ["lint", "--root", str(tmp_path)])
    assert result.exit_code == 2
    lines = result.stderr.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith(REFUSAL)
    entry = json.loads(lines[1])
    assert entry["event"] == "command_failed"
    assert entry["command"] == "lint"
    assert entry["exit_code"] == 2


def test_a_real_process_at_the_default_level_prints_only_the_message(tmp_path: Path) -> None:
    code, stderr = brg_lint_in(tmp_path, None)
    assert code == 2
    assert len(stderr.splitlines()) == 1
    assert "command_failed" not in stderr


def test_an_invalid_log_level_prints_only_the_configuration_message(tmp_path: Path) -> None:
    """A real process: inside pytest an earlier test may have configured the logger already, which
    would hide the last-resort handler printing a bare `command_failed` line."""
    code, stderr = brg_lint_in(tmp_path, "LOUD")
    assert code == 2
    assert stderr.strip() == "brg lint: invalid configuration: log_level"
    assert "command_failed" not in stderr
