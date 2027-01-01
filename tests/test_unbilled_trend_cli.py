"""`report unbilled-trend` from the command line: the months, the file and the empty pile."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from billing_setup import seed_release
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
        ) VALUES ('smp-utc-1', 'S-UTC1', ?, 'groundwater', '2026-01-05T08:00:00Z', 'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-utc-1', 'smp-utc-1', ?, 'released', '2026-01-05T08:00:00Z',
                  '2027-06-30T08:00:00Z', 4500, 0)
        """,
        (METHOD_ANALYTE,),
    )
    seed_release(database, "tst-utc-1", on="2026-02-10")
    return str(database.path)


def test_the_report_prints_the_months(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "unbilled-trend", "--at", "2026-03-31", "--days", "3"]
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "4500" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "trend.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "unbilled-trend",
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


def test_a_month_with_an_empty_pile_still_reads_as_a_row(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "unbilled-trend", "--at", "2026-01-31", "--days", "1"]
    )
    assert result.exit_code == 0, result.output
    assert "2026-01" in result.output
    assert "cents unbilled 0" in result.output
