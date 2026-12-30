"""Structured logging: configuration, levels and JSON shape."""

from __future__ import annotations

import json

import pytest

from specima.logging import configure_logging, get_logger, log_command


def test_info_is_silent_at_the_default_level(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="warning")
    get_logger("test").info("hidden")
    assert capsys.readouterr().err == ""


def test_info_is_emitted_as_json_when_enabled(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="info")
    log_command(get_logger("test"), command="db.init", outcome="ok", database="lab.db")
    line = capsys.readouterr().err.strip()
    payload = json.loads(line)
    assert payload["event"] == "command"
    assert payload["command"] == "db.init"
    assert payload["outcome"] == "ok"
    assert payload["database"] == "lab.db"
    assert payload["level"] == "info"
    assert payload["timestamp"].endswith("Z")


def test_the_console_renderer_is_not_json(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="info", json_output=False)
    log_command(get_logger("test"), command="db.status", outcome="ok")
    output = capsys.readouterr().err
    assert "command" in output
    assert not output.strip().startswith("{")


def test_debug_records_are_filtered_at_info(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="info")
    get_logger("test").debug("too quiet")
    assert capsys.readouterr().err == ""


def test_an_unknown_level_is_refused() -> None:
    with pytest.raises(ValueError):
        configure_logging(level="chatty")
