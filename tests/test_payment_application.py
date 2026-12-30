"""Applying a payment to the oldest open invoices first.

The rule is the same allocation rule applied repeatedly, so what these tests pin is the
order, the stopping point, and the two refusals: a payment that is already spent, and a
client with nothing open to apply it to.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import RuleViolation, StateError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.payment_ledger import unapplied_payments

START = datetime(2026, 4, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    now = format_instant(START)
    handle.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline', 0, 30, ?, ?)
        """,
        (CLIENT, now, now),
    )
    yield handle
    handle.close()


def _invoice(database: Database, *, suffix: str, due: str, total_cents: int) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda n: suffix.encode()[:1] * n)
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-31', ?,
                  ?, 0, 0, ?, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, due, total_cents, total_cents, now, now),
    )
    return invoice_id


def _payment(database: Database, amount: str, reference: str = "PAY-1") -> str:
    return BillingRepository(database).record_payment(
        actor="nour",
        client_id=CLIENT,
        amount=amount,
        method="bank_transfer",
        received_on="2026-04-25",
        reference=reference,
    )


def test_a_payment_fills_the_oldest_invoice_first(database: Database) -> None:
    older = _invoice(database, suffix="A", due="2026-04-05", total_cents=5000)
    newer = _invoice(database, suffix="B", due="2026-04-20", total_cents=5000)
    payment_id = _payment(database, "70.00")
    applied = BillingRepository(database).apply_to_oldest(actor="nour", payment_id=payment_id)
    assert applied == [
        {"invoice": "INV-A", "amount_cents": 5000},
        {"invoice": "INV-B", "amount_cents": 2000},
    ]
    repo = BillingRepository(database)
    assert repo.get_invoice(older).status == "paid"
    assert repo.get_invoice(newer).status == "part_paid"
    assert repo.get_invoice(newer).paid_cents == 2000


def test_a_payment_stops_when_it_runs_out(database: Database) -> None:
    _invoice(database, suffix="A", due="2026-04-05", total_cents=10000)
    _invoice(database, suffix="B", due="2026-04-20", total_cents=10000)
    payment_id = _payment(database, "30.00")
    applied = BillingRepository(database).apply_to_oldest(actor="nour", payment_id=payment_id)
    assert applied == [{"invoice": "INV-A", "amount_cents": 3000}]


def test_a_payment_with_nothing_open_is_refused(database: Database) -> None:
    payment_id = _payment(database, "30.00")
    with pytest.raises(RuleViolation, match="no open invoice"):
        BillingRepository(database).apply_to_oldest(actor="nour", payment_id=payment_id)


def test_a_fully_applied_payment_is_refused(database: Database) -> None:
    invoice_id = _invoice(database, suffix="A", due="2026-04-05", total_cents=3000)
    payment_id = _payment(database, "30.00")
    repo = BillingRepository(database)
    repo.apply_to_oldest(actor="nour", payment_id=payment_id)
    assert repo.get_invoice(invoice_id).status == "paid"
    with pytest.raises(RuleViolation, match="already fully applied"):
        repo.apply_to_oldest(actor="nour", payment_id=payment_id)


def test_a_reversed_payment_is_refused(database: Database) -> None:
    _invoice(database, suffix="A", due="2026-04-05", total_cents=3000)
    payment_id = _payment(database, "30.00")
    repo = BillingRepository(database)
    repo.reverse_payment(actor="nour", payment_id=payment_id, reason="returned by the bank")
    with pytest.raises(StateError, match="reversed payment"):
        repo.apply_to_oldest(actor="nour", payment_id=payment_id)


def test_the_unapplied_money_is_listed_oldest_first(database: Database) -> None:
    """Cash in the bank the ledger still owes a client against: the month-end question."""
    _invoice(database, suffix="A", due="2026-04-05", total_cents=5000)
    first = _payment(database, "30.00", reference="PAY-OLD")
    database.execute("UPDATE payments SET received_on = '2026-04-02' WHERE id = ?", (first,))
    _payment(database, "20.00", reference="PAY-NEW")
    rows = unapplied_payments(database)
    assert [row["reference"] for row in rows] == ["PAY-OLD", "PAY-NEW"]
    assert [row["unapplied_cents"] for row in rows] == [3000, 2000]


def test_an_applied_payment_leaves_the_unapplied_list(database: Database) -> None:
    invoice_id = _invoice(database, suffix="A", due="2026-04-05", total_cents=3000)
    payment_id = _payment(database, "30.00", reference="PAY-ONE")
    BillingRepository(database).apply_to_oldest(actor="nour", payment_id=payment_id)
    assert unapplied_payments(database) == []
    assert BillingRepository(database).get_invoice(invoice_id).status == "paid"


def test_the_unapplied_list_narrows_to_one_client(database: Database) -> None:
    _payment(database, "15.00", reference="PAY-MINE")
    assert [row["reference"] for row in unapplied_payments(database, client_code="NW-1")] == [
        "PAY-MINE"
    ]
    assert unapplied_payments(database, client_code="nw-1") == unapplied_payments(
        database, client_code="NW-1"
    )


def test_a_reversed_payment_is_not_unapplied_money(database: Database) -> None:
    payment_id = _payment(database, "10.00", reference="PAY-REV")
    BillingRepository(database).reverse_payment(
        actor="nour", payment_id=payment_id, reason="returned"
    )
    assert unapplied_payments(database) == []
