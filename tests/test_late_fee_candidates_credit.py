"""A credited invoice is a late-fee candidate for its balance, not for its total.

The candidate report states what a late account owes, and the office charges interest on that
figure. A credit note reduces what an invoice owes without rewriting what it asked for, so a report
that subtracts the payments and not the credits asks the client for interest on money the laboratory
already gave back.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.late_fee_candidates import late_fee_candidates

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _late_invoice(database: Database) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x21" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-LFC-1', ?, '2026-08-01', '2026-08-31', 'issued', '2026-08-05',
                  '2026-08-31', 10000, 0, 0, 10000, 0, ?, ?)
        """,
        (invoice_id, CLIENT, NOW, NOW),
    )
    return invoice_id


def test_the_candidate_owes_what_is_left_after_the_credit(database: Database) -> None:
    invoice_id = _late_invoice(database)
    database.clock = CLOCK.advance(days=180)
    BillingRepository(database).credit_note(
        actor="nour",
        invoice_id=invoice_id,
        amount="40.00",
        reason="test not chargeable",
        issued_on="2026-09-10",
    )
    rows = late_fee_candidates(database, at=AT)
    assert len(rows) == 1
    assert rows[0]["owed_cents"] == 6000
