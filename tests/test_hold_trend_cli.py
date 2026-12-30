"""`report hold-trend` from the command line: the months, the file and the quiet month."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-htc-1', 'S-HTC1', ?, 'groundwater', '2026-01-05T08:00:00Z', 'in_testing',
                  ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-htc-1', 'smp-htc-1', ?, 'ordered', '2026-01-05T08:00:00Z',
                  '2026-01-08T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at, requested_by, status
        ) VALUES ('hex-htc-1', 'tst-htc-1', 24, 'instrument down', '2026-03-10T09:00:00Z', 'nour',
                  'requested')
        """
    )
    return str(database.path)


def test_the_report_prints_the_months(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "hold-trend", "--at", "2026-03-31", "--days", "3"]
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "3300" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "holds.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "hold-trend",
            "--at",
            "2026-03-31",
            "--days",
            "2",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,clients,tests")


def test_a_month_without_holds_reads_as_a_zero_row(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "hold-trend", "--at", "2026-01-31", "--days", "1"]
    )
    assert result.exit_code == 0, result.output
    assert "cents waiting 0" in result.output
