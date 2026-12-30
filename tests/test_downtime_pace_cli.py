"""`report downtime-pace` from the command line: the months, the file and the quiet month."""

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
        VALUES ('ins-dpc-1', 'AA-1', 'Atomic absorption', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, ended_on, reason,
                                           cost_cents, vendor, created_at)
        VALUES ('mnt-dpc-1', 'ins-dpc-1', '2026-03-02', '2026-03-04', 'repair', 9000,
                'In-house', ?)
        """,
        (NOW,),
    )
    return str(database.path)


def test_the_report_prints_the_months(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "downtime-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "days out of service" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "downtime.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "downtime-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,instruments")


def test_a_quiet_month_reads_as_a_zero_row(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "downtime-pace", "--from", "2026-06-01", "--to", "2026-06-30"],
    )
    assert result.exit_code == 0, result.output
    assert "2026-06" in result.output
