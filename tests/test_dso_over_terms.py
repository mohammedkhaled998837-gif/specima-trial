"""How many days past the agreed terms each client actually paid.

Three rules carry the report: the terms are the account's own rather than one figure for the book,
only cash that stayed settles an invoice, and the mean is the days past the due date, negative when
the account pays early.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.dso_over_terms import dso_over_terms

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _paid_invoice(
    database: Database, *, suffix: str, issued: str, due: str, total: int, settled: str
) -> None:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'paid', ?, ?, ?, 0, 0, ?, ?, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            CLIENT,
            issued,
            issued,
            issued,
            due,
            total,
            total,
            total,
            NOW,
            NOW,
        ),
    )
    payment = f"pay-dot-{suffix}"
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'allocated', ?)
        """,
        (payment, f"REF-DOT-{suffix}", CLIENT, settled, total, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (f"alc-{suffix}", payment, ident, total, f"{settled}T10:00:00Z"),
    )


def test_the_days_past_the_terms_are_read_per_account(database: Database) -> None:
    _paid_invoice(
        database,
        suffix="a",
        issued="2026-01-01",
        due="2026-01-31",
        total=4_000,
        settled="2026-02-10",
    )
    rows = dso_over_terms(database, since="2026-02-01", until="2026-02-28")
    assert [(row["settled"], row["mean_days_over"], row["worst_days"]) for row in rows] == [
        (1, 10, 10)
    ]


def test_paying_early_reads_as_a_negative_number(database: Database) -> None:
    _paid_invoice(
        database,
        suffix="b",
        issued="2026-01-01",
        due="2026-01-31",
        total=4_000,
        settled="2026-01-21",
    )
    rows = dso_over_terms(database, since="2026-01-01", until="2026-01-31")
    assert rows[0]["mean_days_over"] == -10


def test_an_invoice_settled_outside_the_window_is_not_counted(database: Database) -> None:
    _paid_invoice(
        database,
        suffix="c",
        issued="2026-01-01",
        due="2026-01-31",
        total=4_000,
        settled="2026-03-10",
    )
    assert dso_over_terms(database, since="2026-02-01", until="2026-02-28") == []
