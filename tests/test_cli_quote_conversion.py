"""The quote-conversion command answers on screen and in a file."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from specima.cli.main import main
from specima.store.db import Database


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_the_conversion_report_answers_on_screen(database: Database) -> None:
    result = _run(
        database, "report", "quote-conversion", "--from", "2026-10-01", "--to", "2026-10-31"
    )
    assert result.exit_code == 0
    assert "no quotes were issued" in result.output


def test_the_conversion_report_writes_a_file(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "conversion.csv"
    result = _run(
        database,
        "report",
        "quote-conversion",
        "--from",
        "2026-10-01",
        "--to",
        "2026-10-31",
        "--out",
        str(target),
    )
    assert result.exit_code == 0
    assert target.exists()
