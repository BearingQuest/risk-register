import logging
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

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


@pytest.fixture(autouse=True)
def restore_logging() -> Generator[None]:
    """Give every test the `bearing_register` logger as it found it. `configure_logging` (reached by
    every CLI command) replaces the handler, sets the level and turns propagation off, and nothing
    undoes that, so one test's logging state would reach the next one."""
    logger = logging.getLogger("bearing_register")
    handlers, level, propagate, disabled = (
        logger.handlers[:],
        logger.level,
        logger.propagate,
        logger.disabled,
    )
    yield
    logger.handlers[:] = handlers
    logger.setLevel(level)
    logger.propagate = propagate
    logger.disabled = disabled


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None, Any, Any]:
    """Fail a test during which a logging handler failed.

    When a handler's `emit` raises (a write to a closed stream, say), logging calls
    `Handler.handleError`, which prints `--- Logging error ---` and a traceback to stderr and
    carries on, so the test still passes. A test that reads stderr with `capsys` consumes that
    text, and an assertion about other text can match it by accident (the CI failure that led to
    this), so the text is never relied on: the call itself is noted, and only the exception's type
    is reported.
    """
    failures: list[str] = []
    real = logging.Handler.handleError

    def noting(self: logging.Handler, record: logging.LogRecord) -> None:
        failures.append(type(sys.exc_info()[1]).__name__)
        real(self, record)

    logging.Handler.handleError = noting  # type: ignore[method-assign]
    try:
        result = yield
    finally:
        logging.Handler.handleError = real  # type: ignore[method-assign]
    if failures:
        pytest.fail(
            f"a logging handler failed {len(failures)} time(s) during this test "
            f"({', '.join(sorted(set(failures)))}); logging prints its own errors to stderr and "
            "carries on, so nothing else would have failed",
            pytrace=False,
        )
    return result
