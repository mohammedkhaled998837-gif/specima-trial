"""An account's outstanding figure is what is left after the credits as well as the payments.

`report client-balance` says in its own words that its outstanding is the figure `report aging`
buckets, and the two disagreed: aging subtracts the credit notes issued against an invoice and this
line did not. A client with a credit note therefore read as owing more here than in the report
beside it, and the figure is one the office rings a client about.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.client_balance import client_balance
from specima.store.db import Database
from specima.store.money_reports import receivables

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _invoice(database: Database, *, total: int) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x31" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-CB-1', ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-05',
                  '2026-11-04', ?, 0, 0, ?, 0, ?, ?)
        """,
        (invoice_id, CLIENT, total, total, NOW, NOW),
    )
    return invoice_id


def test_the_balance_and_the_receivables_report_agree(database: Database) -> None:
    invoice_id = _invoice(database, total=10_000)
    database.clock = CLOCK.advance(days=220)
    BillingRepository(database).credit_note(
        actor="nour",
        invoice_id=invoice_id,
        amount="40.00",
        reason="test not chargeable",
        issued_on="2026-10-20",
    )
    balance = client_balance(database, at=AT)
    assert balance[0]["outstanding_cents"] == 6000
    owed = sum(row["outstanding_cents"] for row in receivables(database, at=AT))
    assert owed == 6000
