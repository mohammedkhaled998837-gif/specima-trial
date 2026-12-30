"""`report hold-usage` from the command line: the methods, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-huc-1', 'S-HUC1', ?, 'soil', '2026-03-02T07:00:00Z', 'resulted',
                '2026-03-02T07:00:00Z', '2026-03-02T07:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-huc-1', 'smp-huc-1', ?, 'resulted', '2026-03-02T09:00:00Z',
                '2026-03-04T21:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-huc-1', 'tst-huc-1', '1.0', 'none', 1, '2026-03-03T10:00:00Z', 'hala',
                'draft', NULL, NULL)
        """
    )
    return str(database.path)


def test_the_report_names_the_method(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "hold-usage", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in result.output
    assert "results past the hold 0 across 1 methods" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "hold.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "hold-usage",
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
        ["--db", db_path, "report", "hold-usage", "--from", "2027-03-01", "--to", "2027-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no result was entered in this window" in result.output
