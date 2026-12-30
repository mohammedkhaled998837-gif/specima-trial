"""`report application-lag` from the command line: the accounts, the file and the empty window."""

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
    database.execute("UPDATE clients SET code = 'AL-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-al-1', 'INV-AL1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-01',
                  '2026-03-03', 1000, 0, 0, 1000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES ('pay-al-1', 'REF-AL1', ?, '2026-02-05', 1000, 'bank_transfer', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('alc-al-1', 'pay-al-1', 'inv-al-1', 1000, '2026-02-08T08:00:00Z')
        """
    )
    return str(database.path)


def test_the_report_prints_the_wait(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "application-lag",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "AL-1" in result.output
    assert "3" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "lag.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "application-lag",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,payments,applied")


def test_a_window_without_money_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "application-lag",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no money was received" in result.output
