"""The downtime command answers on screen and refuses a reversed window."""

from __future__ import annotations

from click.testing import CliRunner

from specima.cli.main import main
from specima.store.db import Database


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_the_downtime_report_answers_on_screen(database: Database) -> None:
    result = _run(
        database, "report", "instrument-downtime", "--from", "2026-05-01", "--to", "2026-05-31"
    )
    assert result.exit_code == 0
    assert "nothing was out of service" in result.output


def test_the_downtime_report_refuses_a_reversed_window(database: Database) -> None:
    result = _run(
        database, "report", "instrument-downtime", "--from", "2026-05-31", "--to", "2026-05-01"
    )
    assert result.exit_code == 2
    assert "must end on or after" in result.output
