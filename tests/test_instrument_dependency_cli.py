"""`report instrument-dependency` from the command line: the bench, the file and the horizon."""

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
        VALUES ('ins-depc-1', 'IC-6', 'Ion chromatograph', 'active', ?, ?)
        """,
        (NOW, NOW),
    )
    database.execute("UPDATE methods SET instrument_id = 'ins-depc-1' WHERE id = ?", (METHOD,))
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-depc-1', 'S-DEPC1', ?, 'soil', '2026-03-14T07:00:00Z', 'in_testing',
                ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-depc-1', 'smp-depc-1', ?, 'ordered', '2026-03-14T08:00:00Z',
                '2026-03-20T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    return str(database.path)


def test_the_report_prints_the_bench(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "instrument-dependency", "--at", "2026-03-14"]
    )
    assert result.exit_code == 0, result.output
    assert "IC-6" in result.output


def test_the_horizon_narrows_the_promised_work(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "--json",
            "report",
            "instrument-dependency",
            "--at",
            "2026-03-14",
            "--days",
            "2",
        ],
    )
    assert result.exit_code == 0, result.output
    assert '"tests_due": 0' in result.output


def test_the_report_writes_the_bench_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "bench.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-dependency",
            "--at",
            "2026-03-14",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("instrument,name,status")
