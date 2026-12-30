"""The crash handler must record a failure and, given a DSN, send it.

The transport is faked, so no test reaches the network. What is under test is the
wiring: an unexpected exception reaches both consumers, and a credential in the
event never leaves the process.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import sentry_sdk
from sentry_sdk.transport import Transport

from specima import telemetry
from specima.cli.support import handle_errors
from specima.errors import NotFoundError
from specima.telemetry import (
    error_log_path,
    init_error_tracking,
    record_error,
    report_exception,
    scrub_event,
    tracking_enabled,
)


class RecordingTransport(Transport):
    """A transport that keeps the envelopes instead of sending them."""

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        super().__init__(options)
        self.envelopes: list[Any] = []

    def capture_envelope(self, envelope: Any) -> None:
        self.envelopes.append(envelope)


@pytest.fixture(autouse=True)
def _no_collector(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(telemetry.DSN_ENV, raising=False)
    init_error_tracking("")


def test_without_a_dsn_nothing_is_initialised() -> None:
    assert init_error_tracking() is False
    assert tracking_enabled() is False


def test_the_log_path_follows_the_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "nested" / "errors.jsonl"
    monkeypatch.setenv(telemetry.ERROR_LOG_ENV, str(target))
    assert error_log_path() == target


def test_the_log_path_defaults_to_the_state_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(telemetry.ERROR_LOG_ENV, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", "/var/state")
    assert error_log_path() == Path("/var/state/specima/errors.jsonl")


def test_a_failure_is_written_locally_without_a_collector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "errors.jsonl"
    monkeypatch.setenv(telemetry.ERROR_LOG_ENV, str(target))

    def divide() -> float:
        return 1 / 0

    with pytest.raises(ZeroDivisionError) as raised:
        divide()
    path = report_exception(raised.value, command="specima result history")
    written = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert written["command"] == "specima result history"
    assert written["kind"] == "ZeroDivisionError"
    assert "ZeroDivisionError" in written["traceback"]


def test_the_traceback_is_capped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(telemetry.ERROR_LOG_ENV, str(tmp_path / "errors.jsonl"))
    error = RuntimeError("x" * (telemetry.MAXIMUM_TRACEBACK * 2))
    path = record_error(error, command="specima doctor")
    written = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert len(written["traceback"]) <= telemetry.MAXIMUM_TRACEBACK


def test_a_configured_dsn_sends_the_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(telemetry.ERROR_LOG_ENV, str(tmp_path / "errors.jsonl"))
    transport = RecordingTransport()
    sentry_sdk.init(dsn="https://key@example.invalid/1", transport=transport)
    monkeypatch.setattr(telemetry._STATE, "enabled", True)
    try:
        report_exception(ValueError("bad batch file"), command="specima result import")
        sentry_sdk.get_client().flush()
    finally:
        sentry_sdk.init(dsn="")
    assert transport.envelopes, "the event never reached the transport"
    bodies = [
        json.dumps(item.payload.json)
        for envelope in transport.envelopes
        for item in envelope.items
        if getattr(item, "payload", None) is not None
    ]
    assert any("bad batch file" in body for body in bodies), bodies


def test_scrubbing_removes_credentials_and_request_bodies() -> None:
    event: dict[str, Any] = {
        "extra": {"password": "hunter2", "sample_code": "S-1"},
        "tags": {"authorization": "Bearer abc"},
        "contexts": {"api_key": "sk-live"},
        "request": {"cookies": {"session": "1"}, "data": {"x": 1}, "url": "http://x"},
    }
    scrubbed = scrub_event(event, {})
    assert scrubbed["extra"]["password"] == "[redacted]"
    assert scrubbed["extra"]["sample_code"] == "S-1"
    assert scrubbed["tags"]["authorization"] == "[redacted]"
    assert scrubbed["contexts"]["api_key"] == "[redacted]"
    assert "cookies" not in scrubbed["request"]
    assert "data" not in scrubbed["request"]
    assert scrubbed["request"]["url"] == "http://x"


def test_scrubbing_tolerates_an_event_without_sections() -> None:
    assert scrub_event({"message": "boom"}, {}) == {"message": "boom"}


def test_the_crash_handler_reports_and_re_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "errors.jsonl"
    monkeypatch.setenv(telemetry.ERROR_LOG_ENV, str(target))

    @handle_errors
    def explode() -> None:
        raise RuntimeError("the laboratory is on fire")

    with pytest.raises(RuntimeError, match="on fire"):
        explode()
    written = json.loads(target.read_text(encoding="utf-8").splitlines()[-1])
    assert written["kind"] == "RuntimeError"


def test_the_crash_handler_leaves_a_domain_error_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing record is an answer, not a crash: it must not reach the log."""
    target = tmp_path / "errors.jsonl"
    monkeypatch.setenv(telemetry.ERROR_LOG_ENV, str(target))

    @handle_errors
    def refuse() -> None:
        raise NotFoundError("no such sample")

    with pytest.raises(SystemExit):
        refuse()
    assert not target.exists()


def test_the_default_log_never_lands_in_the_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The default is the state directory, so a command run in a checkout cannot
    drop a log into the tree it was run from."""
    monkeypatch.delenv(telemetry.ERROR_LOG_ENV, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    path = telemetry.error_log_path()
    assert path == tmp_path / "specima" / "errors.jsonl"
    assert path.parent != tmp_path
