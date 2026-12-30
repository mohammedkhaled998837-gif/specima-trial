"""`report rush-method` from the command line: the premium, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database
from specima.store.testing import TestRepository


@pytest.fixture
def db_path(database: Database) -> str:
    stamp = "2026-03-14T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('s-rmc-1', 'S-RMC1', ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (CLIENT, stamp, stamp, stamp, stamp),
    )
    TestRepository(database).order_test(
        actor="nour", sample_id="s-rmc-1", method_analyte_id=METHOD_ANALYTE, rush=True
    )
    return str(database.path)


def test_the_report_prints_the_methods(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "rush-method", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in result.output
    assert "premium_cents" in result.output


def test_the_report_writes_the_methods_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "rush.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "rush-method",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("method,name,tests")


def test_a_window_with_no_order_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "rush-method", "--from", "2026-09-01", "--to", "2026-09-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no test was ordered in this window" in result.output
