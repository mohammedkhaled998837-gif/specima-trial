"""Taking an allocation off an invoice.

A reversal is the allocation read backwards, so the tests that matter are that the invoice owes
the money again, that the payment holds it again, that the row is marked rather than deleted,
and that the reports which sum allocations stop counting it.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.money_reports import open_invoices
from specima.store.payment_ledger import list_payments, unapplied_payments

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, total: int, status: str = "issued") -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x0c" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-3', ?, '2026-03-01', '2026-03-31', ?, '2026-03-31',
                  '2026-04-30', ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, lab_setup.CLIENT, status, total, total, NOW, NOW),
    )
    return ident


def _payment(database: Database, *, amount: str = "100.00") -> str:
    return BillingRepository(database).record_payment(
        actor="nour",
        client_id=lab_setup.CLIENT,
        amount=amount,
        method="bank_transfer",
        received_on="2026-03-14",
        reference="PAY-U1",
    )


def test_the_invoice_owes_the_money_again(database: Database) -> None:
    repo = BillingRepository(database)
    invoice_id = _invoice(database, total=10_000)
    payment_id = _payment(database)
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice_id, amount="40.00")
    result = repo.unapply_allocation(
        actor="nour", payment_id=payment_id, invoice_id=invoice_id, reason="wrong invoice"
    )
    assert result["amount_cents"] == 4_000
    assert result["paid_cents"] == 0
    assert result["outstanding_cents"] == 10_000
    assert result["status"] == "issued"
    assert repo.get_invoice(invoice_id).status == "issued"


def test_the_payment_holds_the_money_again(database: Database) -> None:
    repo = BillingRepository(database)
    invoice_id = _invoice(database, total=10_000)
    payment_id = _payment(database)
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice_id, amount="100.00")
    assert unapplied_payments(database) == []
    assert repo.get_invoice(invoice_id).status == "paid"
    repo.unapply_allocation(
        actor="nour", payment_id=payment_id, invoice_id=invoice_id, reason="wrong invoice"
    )
    assert unapplied_payments(database)[0]["unapplied_cents"] == 10_000
    assert list_payments(database)[0]["status"] == "received"


def test_the_row_stays_and_is_marked(database: Database) -> None:
    repo = BillingRepository(database)
    invoice_id = _invoice(database, total=10_000)
    payment_id = _payment(database)
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice_id, amount="10.00")
    repo.unapply_allocation(
        actor="nour", payment_id=payment_id, invoice_id=invoice_id, reason="wrong invoice"
    )
    row = database.query_one(
        "SELECT reversed_at, reversed_reason FROM payment_allocations WHERE payment_id = ?",
        (payment_id,),
    )
    assert row is not None
    assert row["reversed_at"] is not None
    assert row["reversed_reason"] == "wrong invoice"
    assert database.scalar("SELECT count(*) FROM payment_allocations") == 1


def test_the_invoice_is_back_in_the_receivables(database: Database) -> None:
    repo = BillingRepository(database)
    invoice_id = _invoice(database, total=10_000)
    payment_id = _payment(database)
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice_id, amount="10.00")
    assert open_invoices(database, at="2026-04-01")[0]["outstanding_cents"] == 9_000
    repo.unapply_allocation(
        actor="nour", payment_id=payment_id, invoice_id=invoice_id, reason="wrong invoice"
    )
    assert open_invoices(database, at="2026-04-01")[0]["outstanding_cents"] == 10_000


def test_an_allocation_that_is_not_there_is_refused(database: Database) -> None:
    repo = BillingRepository(database)
    invoice_id = _invoice(database, total=10_000)
    payment_id = _payment(database)
    with pytest.raises(RuleViolation, match="no live allocation"):
        repo.unapply_allocation(
            actor="nour", payment_id=payment_id, invoice_id=invoice_id, reason="nothing there"
        )
