"""Late-payment interest, charged as its own numbered invoice.

A fee on a document the client already has is not a fee they can account for, so the tests that
matter are that the interest is simple, that it is refused before the due date, and that the new
invoice carries its own number, line and due date.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository, Invoice
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, due: str = "2026-03-01", total: int = 100_000) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x11" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-L1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-01', ?,
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, lab_setup.CLIENT, due, total, total, NOW, NOW),
    )
    return ident


def _fee(
    database: Database, invoice_id: str, *, as_of: str = "2026-03-11", rate_bp: int = 1_200
) -> Invoice:
    return BillingRepository(database).late_fee_invoice(
        actor="nour", invoice_id=invoice_id, as_of=as_of, rate_bp=rate_bp
    )


def test_the_interest_is_simple_and_based_on_the_balance(database: Database) -> None:
    invoice_id = _invoice(database)
    fee = _fee(database, invoice_id)
    # 100000 cents at 1200 bp a year for 10 days = 100000 * 1200 * 10 / (10000 * 365)
    assert fee.net_cents == 328
    assert fee.total_cents == 328
    assert fee.status == "draft"


def test_the_fee_is_its_own_invoice_with_its_own_number_and_due_date(database: Database) -> None:
    invoice_id = _invoice(database)
    fee = _fee(database, invoice_id)
    assert fee.number != "INV-L1"
    assert fee.issue_date == "2026-03-11"
    assert fee.due_date == "2026-04-10"
    line = database.query_one(
        "SELECT kind, description FROM invoice_lines WHERE invoice_id = ?", (fee.id,)
    )
    assert line is not None
    assert line["kind"] == "surcharge"
    assert "INV-L1" in str(line["description"])


def test_an_invoice_that_is_not_late_cannot_be_charged(database: Database) -> None:
    invoice_id = _invoice(database, due="2026-03-20")
    with pytest.raises(RuleViolation, match="not late yet"):
        _fee(database, invoice_id, as_of="2026-03-11")


def test_a_rate_outside_the_range_is_refused(database: Database) -> None:
    invoice_id = _invoice(database)
    with pytest.raises(InputError, match="between 0 and 10000"):
        _fee(database, invoice_id, rate_bp=0)


def test_an_invoice_that_owes_nothing_takes_no_fee(database: Database) -> None:
    invoice_id = _invoice(database, total=0)
    with pytest.raises(RuleViolation, match="owes nothing"):
        _fee(database, invoice_id)
