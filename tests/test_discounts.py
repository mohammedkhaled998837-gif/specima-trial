"""The discount a client earns for paying early.

A discount is a credit note with a number, so the tests that matter are that the percentage is
taken from what is still owed rather than from the total, that the note carries a number and a
reason, and that a discount which rounds to nothing is refused instead of recorded as an empty
note.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository, Invoice
from specima.store.db import Database
from specima.store.discounts import apply_discount

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, total: int, status: str = "issued", paid: int = 0) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x0b" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-7', ?, '2026-03-01', '2026-03-31', ?, '2026-03-31',
                  '2026-04-30', ?, 0, 0, ?, ?, ?, ?)
        """,
        (ident, lab_setup.CLIENT, status, total, total, paid, NOW, NOW),
    )
    return ident


def _discount(database: Database, invoice_id: str, *, basis_points: int = 250) -> Invoice:
    return apply_discount(
        BillingRepository(database),
        actor="nour",
        invoice_id=invoice_id,
        basis_points=basis_points,
        reason="paid within ten days",
        issued_on="2026-03-14",
    )


def test_the_discount_is_a_credit_note_with_a_number(database: Database) -> None:
    invoice_id = _invoice(database, total=10_000)
    credited = _discount(database, invoice_id)
    assert credited.credited_cents == 250
    assert credited.outstanding_cents == 9_750
    note = database.query_one(
        "SELECT number, reason, amount_cents FROM credit_notes WHERE invoice_id = ?",
        (invoice_id,),
    )
    assert note is not None
    assert note["reason"] == "paid within ten days"
    assert int(str(note["amount_cents"])) == 250
    assert str(note["number"]).startswith("CRN-")


def test_the_percentage_is_taken_from_what_is_still_owed(database: Database) -> None:
    invoice_id = _invoice(database, total=10_000, status="part_paid", paid=6_000)
    credited = _discount(database, invoice_id)
    assert credited.credited_cents == 100
    assert credited.outstanding_cents == 3_900


def test_a_draft_or_void_invoice_takes_no_discount(database: Database) -> None:
    invoice_id = _invoice(database, total=10_000, status="draft")
    with pytest.raises(RuleViolation, match="only an open invoice"):
        _discount(database, invoice_id)


def test_a_discount_of_nothing_is_refused(database: Database) -> None:
    invoice_id = _invoice(database, total=10_000)
    with pytest.raises(InputError, match="must be positive"):
        _discount(database, invoice_id, basis_points=0)
    with pytest.raises(InputError, match="cannot exceed"):
        _discount(database, invoice_id, basis_points=20_000)


def test_a_discount_that_rounds_to_nothing_is_refused(database: Database) -> None:
    invoice_id = _invoice(database, total=10)
    with pytest.raises(RuleViolation, match="rounds to nothing"):
        _discount(database, invoice_id, basis_points=1)
