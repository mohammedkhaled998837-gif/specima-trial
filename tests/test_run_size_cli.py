"""`report run-size` from the command line: the methods, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-rsc-1', 'R-RSC1', ?, 'hala', 'completed', '2026-03-05T08:00:00Z',
                '2026-03-05T12:00:00Z')
        """,
        (METHOD,),
    )
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-rsc-1', 'S-RSC1', ?, 'soil', '2026-03-04T07:00:00Z', 'resulted',
                '2026-03-04T07:00:00Z', '2026-03-04T07:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-rsc-1', 'smp-rsc-1', ?, 'resulted', '2026-03-04T09:00:00Z',
                '2026-03-09T09:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO run_tests (run_id, sample_test_id, position, dilution_factor)
        VALUES ('run-rsc-1', 'tst-rsc-1', 1, 1)
        """
    )
    return str(database.path)


def test_the_report_sizes_the_run(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "run-size", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "single-test runs 1 across 1 methods" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "runs.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "run-size",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "run-size", "--from", "2026-05-01", "--to", "2026-05-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no run was started in this window" in result.output
