import logging
import sys
import tempfile
from collections.abc import Generator
from pathlib import Path
from typing import Any

import _templates
import pytest
from _git import with_default_branch


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="rewrite tests/golden/lint/*.txt from the current lint output, then review the diff",
    )


def pytest_collection_finish(session: pytest.Session) -> None:
    """Build, once in this process (so once per xdist worker), the registers the selected tests
    copy (`tests/_templates.py`). Collection is over and no test has started, so nothing a test
    patches or sets can reach one; a run that selects no test using them builds nothing."""
    if session.config.option.collectonly:
        return
    modules = {m for item in session.items if (m := getattr(item, "module", None)) is not None}
    names = _templates.needed_by(modules)
    if names:
        templates = _templates.Templates(
            Path(tempfile.mkdtemp(prefix="brg-templates-")), _templates.REGISTRY
        )
        _templates.install(templates)
        templates.build(names)


@pytest.fixture(scope="session", autouse=True)
def templates_are_untouched() -> Generator[None]:
    """At the end of the session no register template differs from what was built, and the store
    is removed."""
    yield
    templates = _templates.install(None)
    if templates is not None:
        changed = templates.untouched()
        templates.discard()
        assert not changed, f"a test changed the register template(s) {changed}"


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
