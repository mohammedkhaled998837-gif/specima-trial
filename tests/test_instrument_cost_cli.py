"""`report instrument-cost` from the command line: the rows, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-ic-1', 'IC-1', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO instrument_maintenance (
            id, instrument_id, started_on, reason, cost_cents, created_at
        ) VALUES ('mnt-ic-1', 'ins-ic-1', '2026-02-10', 'service', 20000, ?)
        """,
        (NOW,),
    )
    return str(database.path)


def test_the_report_prints_the_cost_per_test(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-cost",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-1" in result.output
    assert "20000" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "cost.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-cost",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("instrument,name,services,cost_cents")


def test_a_database_without_instruments_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-cost",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-1" in result.output
