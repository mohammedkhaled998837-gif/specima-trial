"""The rejection-reasons command answers on screen and in a file."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from specima.cli.main import main
from specima.store.db import Database


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_the_reason_report_answers_on_screen(database: Database) -> None:
    result = _run(
        database, "report", "rejection-reasons", "--from", "2026-10-01", "--to", "2026-10-31"
    )
    assert result.exit_code == 0
    assert "nothing was rejected" in result.output


def test_the_reason_report_narrows_to_a_client(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "reasons.csv"
    result = _run(
        database,
        "report",
        "rejection-reasons",
        "--from",
        "2026-10-01",
        "--to",
        "2026-10-31",
        "--client",
        "NW-1",
        "--out",
        str(target),
    )
    assert result.exit_code == 0
    assert target.exists()
