"""A stopped account owes what is left after the credits, not the invoice totals.

The stopped-account list is read at the review that decides whether the account comes back, and the
figure it puts on the table is what the stop is worth. A credit note reduces what the invoice owes
without rewriting the total, so a list that subtracts only the payments overstates the debt.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.stopped_clients import stopped_clients

NOW = format_instant(START)
CLOCK = FixedClock(START)


def test_the_stopped_account_owes_the_credited_balance(database: Database) -> None:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x41" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-SC-1', ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-05',
                  '2026-11-04', 10000, 0, 0, 10000, 0, ?, ?)
        """,
        (invoice_id, CLIENT, NOW, NOW),
    )
    database.clock = CLOCK.advance(days=220)
    BillingRepository(database).credit_note(
        actor="nour",
        invoice_id=invoice_id,
        amount="40.00",
        reason="test not chargeable",
        issued_on="2026-10-20",
    )
    ClientRepository(database).set_status(actor="nour", client_id=CLIENT, status="on_hold")
    rows = stopped_clients(database)
    assert len(rows) == 1
    assert rows[0]["owed_cents"] == 6000
