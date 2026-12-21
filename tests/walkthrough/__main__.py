"""`python -m walkthrough` (run by `make walkthrough`): play every scenario, one line each.

Exit 0 only if every scenario passed. A failed scenario shows what it expected and the last lines
of the screen; the transcript (everything brg printed, every answer sent, marked) has the rest.
Needs a Unix terminal that can open a pseudo-terminal; on Windows, or where none can be opened, it
says so and exits 2.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from walkthrough.playback import FAIL, NOT_RUN, PASS, SETUP_SCENARIO, Workspace, selected
from walkthrough.ptydriver import can_open_pty
from walkthrough.scenarios import Scenario


def _say(line: str = "") -> None:
    sys.stdout.write(f"{line}\n")
    sys.stdout.flush()


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m walkthrough",
        description="Play brg's interactive scenarios in a real pseudo-terminal.",
    )
    parser.add_argument("--list", action="store_true", help="list the scenarios and exit")
    parser.add_argument(
        "--only", action="append", metavar="TEXT", help="run scenarios whose name contains TEXT"
    )
    parser.add_argument(
        "--keep", action="store_true", help="keep the temporary folders (their path is printed)"
    )
    parser.add_argument("--transcript", type=Path, metavar="PATH", help="write the transcript here")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    chosen = selected(args.only)
    if args.list:
        for scenario in chosen:
            _say(scenario.name)
        return 0
    if not chosen:
        sys.stderr.write("walkthrough: no scenario matches --only\n")
        return 2
    if (reason := can_open_pty()) is not None:
        sys.stderr.write(f"walkthrough: {reason}; run it in a Mac or Linux terminal\n")
        return 2
    if SETUP_SCENARIO not in chosen and any(s.needs_template for s in chosen):
        chosen = (SETUP_SCENARIO, *chosen)  # the register the others start from
    root = Path(tempfile.mkdtemp(prefix="brg-walkthrough-"))
    transcript = args.transcript
    if transcript is None:  # outside `root`, so it survives the clean-up
        transcript = Path(tempfile.mkdtemp(prefix="brg-walkthrough-transcript-")) / "transcript.txt"
    try:
        return _play(chosen, root, transcript.expanduser())
    finally:
        if args.keep:
            _say(f"Kept: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


def _play(chosen: Sequence[Scenario], root: Path, transcript: Path) -> int:
    workspace = Workspace(root, transcript_path=transcript)
    counts = {PASS: 0, FAIL: 0, NOT_RUN: 0}
    for scenario in chosen:
        outcome = workspace.run(scenario)
        counts[outcome.status] += 1
        _say(f"{outcome.status:<8} {outcome.name}")
        if outcome.status != PASS:
            for line in outcome.detail.splitlines():
                _say(f"           {line}")
    workspace.save()
    _say()
    _say(
        f"{len(chosen)} scenarios: {counts[PASS]} passed, {counts[FAIL]} failed, "
        f"{counts[NOT_RUN]} not run"
    )
    _say(f"Transcript: {transcript}")
    return 0 if counts[FAIL] == 0 and counts[NOT_RUN] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
