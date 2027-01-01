"""`report dso-over-terms` from the command line: the accounts, the file and the empty window."""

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
    database.execute("UPDATE clients SET code = 'DS-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-ds-1', 'INV-DS1', ?, '2026-01-01', '2026-01-31', 'paid', '2026-01-01',
                  '2026-01-31', 4000, 0, 0, 4000, 4000, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES ('pay-ds-1', 'REF-DS1', ?, '2026-02-10', 4000, 'bank_transfer', 'allocated', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('alc-ds-1', 'pay-ds-1', 'inv-ds-1', 4000, ?)
        """,
        ("2026-02-10T00:00:00Z",),
    )
    return str(database.path)


def test_the_report_prints_the_days_over(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "dso-over-terms", "--from", "2026-02-01", "--to", "2026-02-28"],
    )
    assert result.exit_code == 0, result.output
    assert "DS-1" in result.output
    assert "10" in result.output


def test_the_report_writes_the_accounts_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "terms.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "dso-over-terms",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,terms_days,settled")


def test_a_window_without_settlements_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "dso-over-terms", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no invoice was settled" in result.output
