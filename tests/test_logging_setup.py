import io
import json
import logging
import sys

import pytest

from bearing_register.logging_setup import (
    JsonFormatter,
    StderrHandler,
    configure_logging,
    new_request_id,
)

SECRET = "s3cr3t-token-value"  # noqa: S105  # a fake value the tests prove is never logged


def records(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


def test_emits_one_json_object_per_line_on_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    request = new_request_id()
    configure_logging("INFO").info("started", extra={"command": "brg"})
    captured = capsys.readouterr()
    assert captured.out == ""
    (entry,) = (json.loads(line) for line in captured.err.splitlines())
    assert entry["event"] == "started"
    assert entry["level"] == "INFO"
    assert entry["request_id"] == request
    assert entry["command"] == "brg"
    assert {"time", "logger"} <= set(entry)


def test_request_ids_differ_per_call() -> None:
    assert new_request_id() != new_request_id()


def test_level_filters_records(capsys: pytest.CaptureFixture[str]) -> None:
    logger = configure_logging("WARNING")
    logger.info("quiet")
    logger.warning("loud")
    assert [entry["event"] for entry in records(capsys)] == ["loud"]


def test_extra_fields_outside_the_allowlist_are_dropped(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO").info("event", extra={"password": SECRET, "command": "brg"})
    err = capsys.readouterr().err
    assert SECRET not in err
    assert '"command": "brg"' in err


def test_format_arguments_and_free_text_never_reach_the_log(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO").info("user said %s", SECRET)
    assert SECRET not in capsys.readouterr().err


def test_exception_text_is_not_logged_only_its_type(capsys: pytest.CaptureFixture[str]) -> None:
    logger = configure_logging("INFO")
    try:
        raise ValueError(SECRET)
    except ValueError:
        logger.exception("failed")
    err = capsys.readouterr().err
    assert SECRET not in err
    assert "Traceback" not in err
    assert json.loads(err)["error_type"] == "ValueError"


def test_reconfiguring_does_not_duplicate_handlers() -> None:
    configure_logging("INFO")
    logger = configure_logging("INFO")
    assert len(logger.handlers) == 1
    assert logger.propagate is False
    assert logger.level == logging.INFO


def test_the_count_fields_are_allowed_and_a_path_field_is_not(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO").info(
        "done", extra={"errors": 1, "warnings": 2, "records": 3, "path": "risks/x.yaml"}
    )
    (entry,) = records(capsys)
    assert (entry["errors"], entry["warnings"], entry["records"]) == (1, 2, 3)
    assert "path" not in entry


def test_the_handler_writes_to_the_stderr_of_the_moment_not_the_one_at_configure_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stream swapped in after configuring (a test runner's capture, a wrapper) and an old one
    closed: the record goes to the new one and logging reports no error of its own (the guard in
    conftest.py fails a test whose handler fails, which is what the old handler did here)."""
    first, second = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stderr", first)
    logger = configure_logging("INFO")
    monkeypatch.setattr(sys, "stderr", second)
    first.close()
    logger.info("after the swap", extra={"command": "brg"})
    (entry,) = (json.loads(line) for line in second.getvalue().splitlines())
    assert entry["event"] == "after the swap"
    assert entry["command"] == "brg"


def test_the_handler_follows_every_later_swap_too(monkeypatch: pytest.MonkeyPatch) -> None:
    logger = configure_logging("INFO")
    for event in ("one", "two", "three"):
        stream = io.StringIO()
        monkeypatch.setattr(sys, "stderr", stream)
        logger.info(event)
        assert [json.loads(line)["event"] for line in stream.getvalue().splitlines()] == [event]


def test_a_failed_write_is_handed_to_handle_error_not_swallowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Logging's contract: when `emit` can't write, it calls `handleError` (which the guard in
    conftest.py watches). A handler that dropped the failure would hide exactly this fault."""

    class Broken:
        def write(self, text: str) -> int:
            raise OSError("no space")

        def flush(self) -> None:
            raise OSError("no space")

    handler = StderrHandler()
    handler.setFormatter(JsonFormatter())
    seen: list[logging.LogRecord] = []
    monkeypatch.setattr(handler, "handleError", seen.append)
    monkeypatch.setattr(sys, "stderr", Broken())
    record = logging.LogRecord("bearing_register", logging.INFO, "f.py", 1, "event", (), None)
    handler.emit(record)
    assert seen == [record]


class TestLoggingStateDoesNotLeakBetweenTests:
    """Two tests that must run in this order: the first changes the package logger the way every
    CLI command does, the second finds it as a new session has it. conftest.py restores it."""

    def test_first_configure_it_loudly(self) -> None:
        configure_logging("DEBUG")
        assert logging.getLogger("bearing_register").propagate is False

    def test_then_it_is_back_as_it_was(self) -> None:
        logger = logging.getLogger("bearing_register")
        assert logger.handlers == []
        assert logger.level == logging.NOTSET
        assert logger.propagate is True
