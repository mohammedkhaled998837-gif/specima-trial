"""`report instrument-cost-pace` from the command line: the months, the file and the quiet month."""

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
        VALUES ('ins-icc-1', 'IC-9', 'Gas chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, reason, cost_cents,
                                           vendor, created_at)
        VALUES ('mnt-icc-1', 'ins-icc-1', '2026-03-04', 'repair', 17500, 'Shimadzu', ?)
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
            "instrument-cost-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "17500" in result.output
    assert "cents spent" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "pace.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-cost-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,windows")


def test_a_month_with_no_service_reads_as_a_zero_row(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-cost-pace",
            "--from",
            "2026-05-01",
            "--to",
            "2026-05-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "2026-05" in result.output


def test_a_window_that_runs_backwards_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-cost-pace",
            "--from",
            "2026-04-01",
            "--to",
            "2026-03-01",
        ],
    )
    assert result.exit_code == 2
