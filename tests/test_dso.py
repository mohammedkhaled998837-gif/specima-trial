"""How long each account took to pay, for the invoices a window settled.

The figure is days from issue to the day the last payment arrived, so the tests that matter
are the ones that decide what counts as settled: cash does, a reversed payment does not, a
credit note does not, and a settlement outside the window belongs to the month it landed in.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.dso import days_to_pay, days_to_pay_by_month

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(
    database: Database,
    *,
    suffix: str,
    issued: str,
    total: int,
    paid: int | None = None,
    client: str | None = None,
) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    paid_cents = total if paid is None else paid
    status = "paid" if paid_cents >= total else "part_paid"
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            client or lab_setup.CLIENT,
            issued,
            issued,
            status,
            issued,
            issued,
            total,
            total,
            paid_cents,
            NOW,
            NOW,
        ),
    )
    return ident


def _settle(
    database: Database,
    *,
    invoice_id: str,
    suffix: str,
    cents: int,
    on: str,
    status: str = "received",
    client: str | None = None,
) -> None:
    payment = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', ?, ?)
        """,
        (payment, f"PAY-{suffix}", client or lab_setup.CLIENT, on, cents, status, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            payment,
            invoice_id,
            cents,
            f"{on}T10:00:00Z",
        ),
    )


def test_the_mean_and_the_worst_invoice_per_client(database: Database) -> None:
    first = _invoice(database, suffix="1", issued="2026-01-01", total=1_000)
    second = _invoice(database, suffix="2", issued="2026-01-01", total=2_000)
    _settle(database, invoice_id=first, suffix="a", cents=1_000, on="2026-01-11")
    _settle(database, invoice_id=second, suffix="b", cents=2_000, on="2026-01-21")
    rows = days_to_pay(database, since="2026-01-01", until="2026-01-31")
    assert rows == [
        {
            "client": "NW-1",
            "name": "Northline Water",
            "settled": 2,
            "mean_days": 15,
            "worst_days": 20,
            "worst_invoice": "INV-2",
        }
    ]


def test_a_reversed_payment_does_not_settle_an_invoice(database: Database) -> None:
    invoice_id = _invoice(database, suffix="3", issued="2026-01-01", total=1_000)
    _settle(
        database, invoice_id=invoice_id, suffix="c", cents=1_000, on="2026-01-05", status="reversed"
    )
    assert days_to_pay(database, since="2026-01-01", until="2026-01-31") == []


def test_an_invoice_settled_outside_the_window_is_left_out(database: Database) -> None:
    invoice_id = _invoice(database, suffix="4", issued="2026-01-01", total=1_000)
    _settle(database, invoice_id=invoice_id, suffix="d", cents=1_000, on="2026-02-03")
    assert days_to_pay(database, since="2026-01-01", until="2026-01-31") == []
    assert days_to_pay(database, since="2026-02-01", until="2026-02-28")[0]["mean_days"] == 33


def test_an_invoice_still_owed_is_not_settled(database: Database) -> None:
    invoice_id = _invoice(database, suffix="5", issued="2026-01-01", total=1_000, paid=400)
    _settle(database, invoice_id=invoice_id, suffix="e", cents=400, on="2026-01-06")
    assert days_to_pay(database, since="2026-01-01", until="2026-01-31") == []


def test_the_window_includes_its_first_and_last_day(database: Database) -> None:
    first = _invoice(database, suffix="6", issued="2026-01-01", total=1_000)
    last = _invoice(database, suffix="7", issued="2026-01-01", total=1_000)
    _settle(database, invoice_id=first, suffix="f", cents=1_000, on="2026-01-01")
    _settle(database, invoice_id=last, suffix="g", cents=1_000, on="2026-01-31")
    rows = days_to_pay(database, since="2026-01-01", until="2026-01-31")
    assert rows[0]["settled"] == 2
    assert rows[0]["worst_days"] == 30


def test_the_slowest_client_is_first_and_a_reversed_window_is_refused(database: Database) -> None:
    slow = _invoice(database, suffix="8", issued="2026-01-01", total=1_000)
    quick = _invoice(database, suffix="9", issued="2026-01-01", total=1_000)
    _settle(database, invoice_id=slow, suffix="h", cents=1_000, on="2026-01-29")
    _settle(database, invoice_id=quick, suffix="i", cents=1_000, on="2026-01-03")
    rows = days_to_pay(database, since="2026-01-01", until="2026-01-31")
    assert [row["client"] for row in rows] == ["NW-1"]
    assert rows[0]["mean_days"] == 15
    with pytest.raises(InputError, match="must end on or after"):
        days_to_pay(database, since="2026-01-31", until="2026-01-01")


def test_the_monthly_figure_groups_by_when_the_money_arrived(database: Database) -> None:
    first = _invoice(database, suffix="m1", issued="2026-02-01", total=1_000)
    second = _invoice(database, suffix="m2", issued="2026-03-01", total=2_000)
    _settle(database, invoice_id=first, suffix="ma", cents=1_000, on="2026-03-02")
    _settle(database, invoice_id=second, suffix="mb", cents=2_000, on="2026-03-20")
    rows = days_to_pay_by_month(database, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["settled"] == 2
    assert rows[0]["worst_days"] == 29
    assert rows[0]["worst_invoice"] == "INV-m1"
