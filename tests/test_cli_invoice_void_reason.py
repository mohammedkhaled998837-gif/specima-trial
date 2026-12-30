"""`invoice show` says why a voided invoice was voided.

The reason was already recorded on the audit entry and the command printed the row without it, so
the operator had to read the log to find out what went wrong.
"""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


@pytest.fixture
def invoice_id(database: Database) -> str:
    created = new_id("inv", clock=CLOCK, random_source=lambda _: b"a" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-9', ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-31',
                  '2026-11-30', 5000, 0, 0, 5000, 0, ?, ?)
        """,
        (created, CLIENT, NOW, NOW),
    )
    return created


def _show(database: Database, invoice_id: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), "invoice", "show", invoice_id])


def test_a_voided_invoice_prints_its_reason(database: Database, invoice_id: str) -> None:
    BillingRepository(database).void_invoice(
        actor="nour", invoice_id=invoice_id, reason="wrong client"
    )
    result = _show(database, invoice_id)
    assert result.exit_code == 0
    assert "voided" in result.output
    assert "wrong client" in result.output


def test_an_open_invoice_prints_no_void_line(database: Database, invoice_id: str) -> None:
    result = _show(database, invoice_id)
    assert result.exit_code == 0
    assert "voided" not in result.output
