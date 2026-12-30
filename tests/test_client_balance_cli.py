"""`report client-balance` from the command line: the table, the totals and the file it writes.

The store test proves the figures; these prove the office can read them - on screen with the two
totals underneath, into a file it can send, and narrowed to one account.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations

NOW = format_instant(START)
CLOCK = FixedClock(START)


@pytest.fixture
def db_path(tmp_path: Path) -> str:
    path = tmp_path / "lab.db"
    handle = Database(path, CLOCK).open()
    apply_migrations(handle)
    handle.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'BAL-1', 'Balance Labs', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    invoice = new_id("inv", clock=CLOCK, random_source=lambda n: b"y" * n)
    handle.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-1', ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-05', '2026-11-04',
                  12000, 0, 0, 12000, 0, ?, ?)
        """,
        (invoice, CLIENT, NOW, NOW),
    )
    handle.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES ('pay-1', 'REF-1', ?, '2026-10-08', 5000, 'bank_transfer', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    handle.close()
    return str(path)


def test_the_report_prints_the_row_and_the_two_totals(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "client-balance", "--at", "2026-10-31"]
    )
    assert result.exit_code == 0, result.output
    assert "BAL-1" in result.output
    assert "12000 cents owed, 5000 cents unapplied" in result.output


def test_the_report_writes_the_same_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "balances.csv"
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-balance", "--at", "2026-10-31", "--out", str(target)],
    )
    assert result.exit_code == 0, result.output
    text = target.read_text()
    assert text.splitlines()[0].startswith("client,name,status,invoiced_cents")
    assert "BAL-1" in text


def test_an_unknown_client_code_stops_with_the_usage_status(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-balance", "--at", "2026-10-31", "--client", "NOPE"],
    )
    assert result.exit_code == 2
    assert "no such client" in result.output
