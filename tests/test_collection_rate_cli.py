"""`report collection-rate` from the command line: the quarters, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute("UPDATE clients SET code = 'CR-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-cr-1', 'INV-CR1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-10',
                  '2026-03-12', 8000, 0, 0, 8000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES ('pay-cr-1', 'REF-CR1', ?, '2026-02-20', 4000, 'bank_transfer', 'allocated', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('alc-cr-1', 'pay-cr-1', 'inv-cr-1', 4000, ?)
        """,
        (NOW,),
    )
    return str(database.path)


def test_the_report_prints_the_rate(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "collection-rate",
            "--from",
            "2026-01-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "CR-1" in result.output
    assert "5000" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "rate.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "collection-rate",
            "--from",
            "2026-01-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,quarter,invoices")


def test_a_window_without_invoices_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "collection-rate",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no invoice was issued" in result.output
