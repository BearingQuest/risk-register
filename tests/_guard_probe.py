"""Two cases for tests/test_logging_guard.py, which runs them in a subprocess.

The file name starts with an underscore, so a plain `pytest` run never collects it: only a run that
names it does. The first case makes a logging handler fail (a write to a closed stream) and
asserts nothing, as the test that led to the guard did; the second is the control.
"""

import io
import logging


def _logger_with(stream: io.StringIO) -> tuple[logging.Logger, logging.Handler]:
    logger = logging.getLogger("guard-probe")
    logger.propagate = False
    handler = logging.StreamHandler(stream)
    logger.addHandler(handler)
    return logger, handler


def test_a_handler_writes_to_a_closed_stream() -> None:
    stream = io.StringIO()
    logger, handler = _logger_with(stream)
    stream.close()
    try:
        logger.warning("nobody reads this")
    finally:
        logger.removeHandler(handler)


def test_a_handler_writes_to_an_open_stream() -> None:
    stream = io.StringIO()
    logger, handler = _logger_with(stream)
    try:
        logger.warning("fine")
    finally:
        logger.removeHandler(handler)
    assert "fine" in stream.getvalue()
