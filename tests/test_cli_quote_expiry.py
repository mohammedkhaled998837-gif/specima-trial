"""The quote expiry commands answer on screen, in a file, and refuse a negative horizon."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from specima.cli.main import main
from specima.store.db import Database


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_the_expiry_report_answers_on_screen(database: Database) -> None:
    result = _run(database, "report", "quote-expiry", "--at", "2026-06-05", "--days", "7")
    assert result.exit_code == 0
    assert "nothing lapses inside the horizon" in result.output


def test_the_lapsed_report_writes_a_file(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "lapsed.csv"
    result = _run(database, "report", "quote-lapsed", "--at", "2026-06-05", "--out", str(target))
    assert result.exit_code == 0
    assert target.exists()


def test_a_negative_horizon_is_refused(database: Database) -> None:
    result = _run(database, "report", "quote-expiry", "--at", "2026-06-05", "--days", "-1")
    assert result.exit_code == 2
    assert "cannot be negative" in result.output
