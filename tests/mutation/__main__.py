"""`python -m mutation FILE` (run by `make mutate`): one line per mutant, a total, the time.

Exit 0 only if no mutant survived and none errored; 1 if one did; 2 if the run was refused (a bad
mutants file, a text that is not found exactly once, a red baseline) or the working tree changed.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from mutation.harness import (
    DEFAULT_SUITE_TIMEOUT,
    DEFAULT_TIMEOUT,
    Refused,
    Target,
    default_workers,
    execute,
)
from mutation.model import load_mutants

ROOT = Path(__file__).resolve().parents[2]


def _say(line: str) -> None:
    sys.stdout.write(f"{line}\n")
    sys.stdout.flush()


def _refuse(lines: Sequence[str]) -> int:
    for line in lines:
        sys.stderr.write(f"mutation: {line}\n")
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m mutation",
        description="Run each mutant of a mutants file alone against the tests that cover it.",
    )
    parser.add_argument("mutants", type=Path, help="a file such as tests/mutation/mutants/pr16.py")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds per run of covering files; a timeout is caught "
        f"(default {DEFAULT_TIMEOUT:g})",
    )
    parser.add_argument(
        "--suite-timeout",
        type=float,
        default=DEFAULT_SUITE_TIMEOUT,
        help="seconds per whole-suite run; a timeout is an error, not a catch "
        f"(default {DEFAULT_SUITE_TIMEOUT:g})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=default_workers(),
        help="mutants run at once (default: CPUs - 1)",
    )
    args = parser.parse_args(argv)
    if args.timeout <= 0 or args.suite_timeout <= 0 or args.workers < 1:
        return _refuse(["--timeout and --suite-timeout must be above 0 and --workers at least 1"])
    try:
        mutants = load_mutants(args.mutants)
        report = execute(
            mutants,
            Target(ROOT),
            timeout=args.timeout,
            suite_timeout=args.suite_timeout,
            workers=args.workers,
            say=_say,
        )
    except ValueError as problem:
        return _refuse([str(problem)])
    except Refused as refused:
        return _refuse(refused.problems)
    _say(report.summary())
    return report.exit_status


if __name__ == "__main__":
    sys.exit(main())
