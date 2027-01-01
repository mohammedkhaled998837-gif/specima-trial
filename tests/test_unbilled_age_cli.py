"""`report unbilled-age` from the command line: the bands, the file and the clean book."""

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
        ) VALUES ('smp-ua-1', 'S-UA1', ?, 'drinking_water', '2026-03-01T08:00:00Z', 'released',
                  ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-ua-1', 'smp-ua-1', ?, 'released', '2026-03-01T08:00:00Z',
                  '2027-06-30T08:00:00Z', 2500, 0)
        """,
        (METHOD_ANALYTE,),
    )
    seed_release(database, "tst-ua-1", on="2026-03-10")
    return str(database.path)


def test_the_report_prints_a_band(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "unbilled-age", "--at", "2026-03-20"]
    )
    assert result.exit_code == 0, result.output
    assert "0-30 days" in result.output
    assert "2500" in result.output


def test_the_report_writes_the_bands_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "bands.csv"
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "unbilled-age", "--at", "2026-03-20", "--out", str(target)],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("band,tests,value_cents")


def test_a_clean_book_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "unbilled-age", "--at", "2026-03-05"]
    )
    assert result.exit_code == 0, result.output
    assert "every released test is on an invoice" in result.output
