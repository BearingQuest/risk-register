from pathlib import Path

import pytest
from _git import with_default_branch


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="rewrite tests/golden/lint/*.txt from the current lint output, then review the diff",
    )


@pytest.fixture
def readable_default_branch(tmp_path: Path) -> None:
    """`brg lint` compares with the default branch, and a plain folder has none to read (W301);
    a test about other findings runs inside a repository that has one."""
    with_default_branch(tmp_path)
