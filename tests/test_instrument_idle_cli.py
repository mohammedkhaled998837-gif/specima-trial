"""`report instrument-idle` from the command line: the days, the file and the reversed window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import METHOD, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-idc-1', 'IC-3', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-idc-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, instrument_id, analyst, status, created_at,
                          updated_at)
        VALUES ('run-idc-1', 'R-IDC1', ?, 'ins-idc-1', 'hala', 'completed',
                '2026-03-02T08:00:00Z', '2026-03-02T08:00:00Z')
        """,
        (METHOD,),
    )
    return str(database.path)


def test_the_report_prints_the_idle_days(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-idle",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-10",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-3" in result.output
    assert "days idle" in result.output


def test_the_report_writes_the_days_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "idle.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-idle",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-10",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("instrument,name,status")


def test_a_window_that_runs_backwards_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-idle",
            "--from",
            "2026-03-05",
            "--to",
            "2026-03-04",
        ],
    )
    assert result.exit_code == 2
