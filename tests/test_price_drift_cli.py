"""`report price-drift` from the command line: the quarters, the file and the empty window."""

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
        VALUES ('smp-pdc-1', 'S-PDC1', ?, 'soil', '2026-03-14T07:00:00Z', 'released',
                '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-pdc-1', 'smp-pdc-1', ?, 'released', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-pdc-1', 'INV-PDC-1', ?, '2026-01-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 3300, 0, 0, 3300, 0, '2026-03-20T08:00:00Z',
                '2026-03-20T08:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, sample_test_id,
                                  quantity, unit_price_cents, amount_cents)
        VALUES ('inl-pdc-1', 'inv-pdc-1', 1, 'test', 'S-PDC1 nitrate', 'tst-pdc-1', 1, 3300,
                3300)
        """
    )
    return str(database.path)


def test_the_report_prints_the_quarters(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "price-drift", "--from", "2026-01-01", "--to", "2026-12-31"],
    )
    assert result.exit_code == 0, result.output
    assert "2026-Q1" in result.output
    assert "3300" in result.output


def test_the_report_writes_the_quarters_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "prices.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "price-drift",
            "--from",
            "2026-01-01",
            "--to",
            "2026-12-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("method,name,quarter")


def test_a_window_with_no_billing_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "price-drift", "--from", "2026-05-01", "--to", "2026-06-30"],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was billed in this window" in result.output
