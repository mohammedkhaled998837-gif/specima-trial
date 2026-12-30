"""Of what was billed each month, how much has been paid.

A client pays March's invoice in April, so the collection rate is read on the month the bill was
issued rather than the month the money arrived. The tests that matter are that the rate is
collected over invoiced, that a month that billed nothing has no rate rather than a perfect one,
and that the client narrowing keeps one account.
"""

from __future__ import annotations

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.cashflow import collections_by_month
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _invoice(database: Database, *, suffix: str, total: int, issued: str) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            lab_setup.CLIENT,
            issued,
            issued,
            issued,
            issued,
            total,
            total,
            NOW,
            NOW,
        ),
    )


def _payment(database: Database, *, reference: str, amount: int, on: str) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: b"\x13" * 10),
            reference,
            lab_setup.CLIENT,
            on,
            amount,
            NOW,
        ),
    )


def test_the_rate_is_collected_over_invoiced(database: Database) -> None:
    _invoice(database, suffix="1", total=100_000, issued="2026-03-05")
    _payment(database, reference="PAY-C1", amount=40_000, on="2026-03-20")
    rows = collections_by_month(database, since="2026-03-01", until="2026-03-31")
    assert rows == [
        {"month": "2026-03", "invoiced_cents": 100_000, "collected_cents": 40_000, "rate_bp": 4_000}
    ]


def test_a_month_that_billed_nothing_has_no_rate(database: Database) -> None:
    _payment(database, reference="PAY-C2", amount=10_000, on="2026-04-02")
    rows = collections_by_month(database, since="2026-04-01", until="2026-04-30")
    assert rows == [
        {"month": "2026-04", "invoiced_cents": 0, "collected_cents": 10_000, "rate_bp": None}
    ]


def test_a_reversed_payment_is_not_collected(database: Database) -> None:
    _invoice(database, suffix="2", total=50_000, issued="2026-03-05")
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, 'PAY-C3', ?, '2026-03-20', 50000, 'bank_transfer', 'reversed', ?)
        """,
        (new_id("pay", clock=CLOCK, random_source=lambda _: b"\x14" * 10), lab_setup.CLIENT, NOW),
    )
    rows = collections_by_month(database, since="2026-03-01", until="2026-03-31")
    assert rows[0]["collected_cents"] == 0
    assert rows[0]["rate_bp"] == 0


def test_the_client_narrowing_keeps_one_account(database: Database) -> None:
    _invoice(database, suffix="3", total=70_000, issued="2026-03-05")
    assert (
        collections_by_month(database, since="2026-03-01", until="2026-03-31", client_code="NW-1")[
            0
        ]["invoiced_cents"]
        == 70_000
    )
    assert (
        collections_by_month(database, since="2026-03-01", until="2026-03-31", client_code="OT-9")
        == []
    )
