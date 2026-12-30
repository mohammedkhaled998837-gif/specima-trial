"""`report matrix-mix` from the command line: the matrices, the file and the empty window."""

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
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-mmc-1', 'INV-MMC-1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 3300, 0, 0, 3300, 0, '2026-03-20T09:00:00Z',
                '2026-03-20T09:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('smp-mmc-1', 'S-MMC1', ?, 'soil', '2026-03-01T07:00:00Z', '2026-03-02T09:00:00Z',
                'released', '2026-03-02T09:00:00Z', '2026-03-09T09:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-mmc-1', 'smp-mmc-1', ?, 'released', '2026-03-02T09:00:00Z',
                '2026-03-07T09:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, sample_test_id,
                                   quantity, unit_price_cents, amount_cents)
        VALUES ('lin-mmc-1', 'inv-mmc-1', 1, 'test', 'test', 'tst-mmc-1', 1, 3300, 3300)
        """
    )
    return str(database.path)


def test_the_report_names_the_matrix(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "matrix-mix", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "soil" in result.output
    assert "cents billed 3300 across 1 matrices" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "matrices.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "matrix-mix",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "soil" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "matrix-mix", "--from", "2026-10-01", "--to", "2026-10-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no sample was booked in during this window" in result.output
