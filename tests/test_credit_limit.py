"""The ceiling on what an account may owe, and the invoice it stops.

The ceiling is checked where the client is asked to owe the money - issuing the invoice -
and against the exposure the report prints, so the two can never disagree. The tests that
matter are the boundary ones: just under, just over, and an account that has paid ahead.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.clients import ClientRepository
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, total: int, suffix: str = "1", status: str = "draft") -> str:
    database.clock = CLOCK.advance(days=17)
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', ?, '2026-03-31', '2026-04-30',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", lab_setup.CLIENT, status, total, total, NOW, NOW),
    )
    return ident


def _limit(database: Database, cents: int | None) -> None:
    ClientRepository(database).set_credit_limit(actor="nour", code="NW-1", cents=cents)


def test_an_invoice_past_the_ceiling_is_refused(database: Database) -> None:
    _limit(database, 10_000)
    invoice_id = _invoice(database, total=12_000)
    with pytest.raises(RuleViolation, match="past its credit limit"):
        BillingRepository(database).issue_invoice(actor="nour", invoice_id=invoice_id)
    assert BillingRepository(database).get_invoice(invoice_id).status == "draft"


def test_an_invoice_under_the_ceiling_is_issued(database: Database) -> None:
    _limit(database, 10_000)
    invoice_id = _invoice(database, total=10_000)
    issued = BillingRepository(database).issue_invoice(actor="nour", invoice_id=invoice_id)
    assert issued.status == "issued"


def test_no_ceiling_means_no_cap(database: Database) -> None:
    _limit(database, None)
    invoice_id = _invoice(database, total=10**8)
    assert (
        BillingRepository(database).issue_invoice(actor="nour", invoice_id=invoice_id).status
        == "issued"
    )


def test_money_already_held_leaves_room_under_the_ceiling(database: Database) -> None:
    repo = BillingRepository(database)
    _limit(database, 10_000)
    issued = _invoice(database, total=8_000, suffix="2", status="issued")
    repo.record_payment(
        actor="nour",
        client_id=lab_setup.CLIENT,
        amount="80.00",
        method="bank_transfer",
        received_on="2026-03-14",
        reference="PAY-9",
    )
    assert repo.get_invoice(issued).status == "issued"
    # 8000 owed less 8000 held is nothing, so the ceiling has room for 10000 more.
    fresh = _invoice(database, total=9_000, suffix="3")
    assert repo.issue_invoice(actor="nour", invoice_id=fresh).status == "issued"


def test_a_zero_ceiling_stops_the_next_invoice(database: Database) -> None:
    _limit(database, 0)
    invoice_id = _invoice(database, total=100)
    with pytest.raises(RuleViolation, match="past its credit limit"):
        BillingRepository(database).issue_invoice(actor="nour", invoice_id=invoice_id)


def test_clearing_the_ceiling_lets_the_invoice_through(database: Database) -> None:
    repo = BillingRepository(database)
    _limit(database, 1_000)
    invoice_id = _invoice(database, total=5_000, suffix="4")
    with pytest.raises(RuleViolation):
        repo.issue_invoice(actor="nour", invoice_id=invoice_id)
    _limit(database, None)
    assert repo.issue_invoice(actor="nour", invoice_id=invoice_id).status == "issued"
    assert ClientRepository(database).by_code_or_fail("NW-1").credit_limit_cents is None
