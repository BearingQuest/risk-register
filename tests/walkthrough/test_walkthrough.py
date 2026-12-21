"""The walkthrough scenarios under pytest: every `brg init` and `brg new` scenario, in a real
pseudo-terminal, with the real `StdinPrompter`. Skipped where no pseudo-terminal can be opened
(the Claude sandbox); runs on a Mac or Linux terminal and in CI."""

import pytest

from walkthrough.playback import NOT_RUN, PASS, Workspace
from walkthrough.ptydriver import can_open_pty
from walkthrough.scenarios import SCENARIOS

_WHY = can_open_pty()
pytestmark = [
    pytest.mark.walkthrough,
    pytest.mark.skipif(
        _WHY is not None,
        reason=f"{_WHY}; the walkthrough runs in a Mac or Linux terminal and in CI",
    ),
]


@pytest.fixture(scope="module")
def workspace(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("walkthrough")
    yield Workspace(root, transcript_path=root / "transcript.txt")


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[scenario.name for scenario in SCENARIOS])
def test_scenario(workspace: Workspace, scenario) -> None:
    outcome = workspace.run(scenario)
    if outcome.status == NOT_RUN:
        pytest.skip(f"not run ({outcome.detail})")
    assert outcome.status == PASS, f"{outcome.detail}\ntranscript: {workspace.transcript_path}"
