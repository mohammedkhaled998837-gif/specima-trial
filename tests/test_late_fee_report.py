"""The interest charged in a window, and what each fee was for.

The fee is its own document, so the record of it is the audit entry the charge left. The tests
that matter are that the fee is listed against the invoice it was charged for, that the days and
the rate come back with it, and that the window and the client narrow it.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.money_reports import late_fees

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, due: str, total: int = 100_000) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-01', ?,
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, due, total, total, NOW, NOW),
    )
    return ident


def test_a_fee_is_listed_against_the_invoice_it_was_charged_for(database: Database) -> None:
    invoice_id = _invoice(database, suffix="1", due="2026-03-01")
    fee = BillingRepository(database).late_fee_invoice(
        actor="nour", invoice_id=invoice_id, as_of="2026-03-11", rate_bp=1_200
    )
    assert late_fees(database, since="2026-03-01", until="2026-03-31") == []
    BillingRepository(database).issue_invoice(actor="desk", invoice_id=fee.id)
    rows = late_fees(database, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["charged_for"] == "INV-1"
    assert rows[0]["fee_invoice"] == fee.number
    assert rows[0]["days_late"] == 10
    assert rows[0]["rate_bp"] == 1_200
    assert rows[0]["amount_cents"] == 328


def test_the_window_is_read_on_the_day_the_fee_was_charged(database: Database) -> None:
    invoice_id = _invoice(database, suffix="2", due="2026-02-01")
    fee = BillingRepository(database).late_fee_invoice(
        actor="nour", invoice_id=invoice_id, as_of="2026-03-11", rate_bp=1_200
    )
    assert late_fees(database, since="2026-03-01", until="2026-03-31") == []
    BillingRepository(database).issue_invoice(actor="desk", invoice_id=fee.id)
    assert late_fees(database, since="2026-01-01", until="2026-02-28") == []
    assert len(late_fees(database, since="2026-03-01", until="2026-03-31")) == 1


def test_a_client_nobody_has_charged_shows_nothing(database: Database) -> None:
    other = new_id("clt", clock=CLOCK, random_source=lambda _: b"\x12" * 10)
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        )
        VALUES (?, 'OT-2', 'Other', 0, 30, ?, ?)
        """,
        (other, NOW, NOW),
    )
    invoice_id = _invoice(database, suffix="3", due="2026-03-01")
    fee = BillingRepository(database).late_fee_invoice(
        actor="nour", invoice_id=invoice_id, as_of="2026-03-11", rate_bp=1_200
    )
    assert late_fees(database, since="2026-03-01", until="2026-03-31") == []
    BillingRepository(database).issue_invoice(actor="desk", invoice_id=fee.id)
    assert late_fees(database, since="2026-03-01", until="2026-03-31", client_code="OT-2") == []
