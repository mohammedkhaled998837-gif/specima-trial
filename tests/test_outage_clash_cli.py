"""`report outage-clash` from the command line: the tests, the file and the clean day."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-ock-1', 'IC-8', 'Ion chromatograph', 'maintenance', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-ock-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-ock-1', 'S-OCK1', ?, 'soil', '2026-03-14T07:00:00Z', 'in_testing',
                '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-ock-1', 'smp-ock-1', ?, 'ordered', '2026-03-14T08:00:00Z',
                '2026-03-20T07:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO instrument_maintenance (id, instrument_id, started_on, ended_on, reason,
                                           cost_cents, vendor, created_at)
        VALUES ('mnt-ock-1', 'ins-ock-1', '2026-03-17', '2026-03-18', 'repair', 0, 'In-house', ?)
        """,
        (NOW,),
    )
    return str(database.path)


def test_the_report_prints_the_clashing_tests(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "outage-clash", "--at", "2026-03-14"]
    )
    assert result.exit_code == 0, result.output
    assert "S-OCK1" in result.output
    assert "IC-8" in result.output


def test_the_report_writes_the_tests_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "outage.csv"
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "outage-clash", "--at", "2026-03-14", "--out", str(target)],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("sample,method,analyte")


def test_a_day_with_no_clash_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "outage-clash", "--at", "2026-03-19"]
    )
    assert result.exit_code == 0, result.output
    assert "no test falls due inside an outage" in result.output
