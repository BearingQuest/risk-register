"""The guard in tests/conftest.py: a test during which a logging handler fails is a failed test.

The cases are in `_guard_probe.py` and run in a real `pytest` subprocess, so this exercises the
conftest hook as CI does, not a copy of it.
"""

import os
import sys
from pathlib import Path

from _proc import run

ROOT = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).with_name("_guard_probe.py")


def probe(case: str) -> tuple[int, str]:
    done = run(
        [
            sys.executable,
            "-m",
            "pytest",
            f"{PROBE}::{case}",
            "-q",
            "-p",
            "no:cacheprovider",
            "--no-cov",
            "--tb=short",
            f"--rootdir={ROOT}",
        ],
        cwd=ROOT,
        env={**os.environ, "COLUMNS": "200"},
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, str(done.stdout)


def test_a_test_during_which_a_logging_handler_fails_is_a_failed_test() -> None:
    status, output = probe("test_a_handler_writes_to_a_closed_stream")
    assert status == 1, output
    assert "a logging handler failed 1 time(s) during this test (ValueError)" in output
    assert "1 failed" in output


def test_the_message_names_the_exception_type_and_nothing_else() -> None:
    _, output = probe("test_a_handler_writes_to_a_closed_stream")
    messages = [line for line in output.splitlines() if "a logging handler failed" in line]
    assert messages  # in the failure and again in the short summary
    assert all("nobody reads this" not in message for message in messages)
    assert all("(ValueError)" in message for message in messages)


def test_a_test_whose_handler_works_passes_under_the_same_guard() -> None:
    status, output = probe("test_a_handler_writes_to_an_open_stream")
    assert status == 0, output
    assert "1 passed" in output
