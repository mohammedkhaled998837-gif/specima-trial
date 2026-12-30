"""The day an invoice was actually sent, and the due date that follows it.

An invoice built at month end is often sent days later, and the client's terms run from the
date on the document. The tests that matter are that the due date moves with it, that a day
in the future is refused, and that issuing without a day leaves the invoice exactly as built.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _draft(database: Database, *, terms: int = 30) -> str:
    database.execute(
        "UPDATE clients SET payment_terms_days = ? WHERE id = ?", (terms, lab_setup.CLIENT)
    )
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x0d" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-5', ?, '2026-02-01', '2026-02-28', 'draft', '2026-02-28',
                  '2026-03-30', 4000, 0, 0, 4000, 0, ?, ?)
        """,
        (ident, lab_setup.CLIENT, NOW, NOW),
    )
    return ident


def test_issuing_on_a_day_moves_the_due_date_with_it(database: Database) -> None:
    invoice_id = _draft(database, terms=30)
    issued = BillingRepository(database).issue_invoice(
        actor="nour", invoice_id=invoice_id, issued_on="2026-03-10"
    )
    assert issued.status == "issued"
    assert issued.issue_date == "2026-03-10"
    assert issued.due_date == "2026-04-09"


def test_issuing_without_a_day_keeps_the_dates_it_was_built_with(database: Database) -> None:
    invoice_id = _draft(database)
    issued = BillingRepository(database).issue_invoice(actor="nour", invoice_id=invoice_id)
    assert issued.issue_date == "2026-02-28"
    assert issued.due_date == "2026-03-30"


def test_a_day_in_the_future_is_refused(database: Database) -> None:
    invoice_id = _draft(database)
    with pytest.raises(InputError, match="cannot be issued in the future"):
        BillingRepository(database).issue_invoice(
            actor="nour", invoice_id=invoice_id, issued_on="2026-03-20"
        )
    assert BillingRepository(database).get_invoice(invoice_id).status == "draft"


def test_the_terms_of_the_client_are_the_ones_that_apply(database: Database) -> None:
    invoice_id = _draft(database, terms=15)
    issued = BillingRepository(database).issue_invoice(
        actor="nour", invoice_id=invoice_id, issued_on="2026-03-01"
    )
    assert issued.due_date == "2026-03-16"
