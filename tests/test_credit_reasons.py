"""Credit notes by reason: where the money given back went.

The rules worth testing are that a month is the month of issue, that each reason is its own row,
and that a share is a share of everything credited in the window.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.credit_reasons import credits_by_reason
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: b"\x05" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-1', ?, '2026-08-01', '2026-08-31', 'issued', '2026-08-02', '2026-09-01',
                  1000, 1000, 100, 1100, 0, ?, ?)
        """,
        (ident, CLIENT, NOW, NOW),
    )
    return ident


def _credit(
    database: Database, *, suffix: str, invoice: str, issued: str, cents: int, reason: str
) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, amount_cents, net_cents, tax_cents, reason, issued_on,
            created_at
        ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
        """,
        (
            new_id("crn", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"CRN-{suffix}",
            invoice,
            cents,
            cents,
            reason,
            issued,
            NOW,
        ),
    )


def test_each_reason_is_its_own_row_with_its_share(database: Database) -> None:
    invoice = _invoice(database)
    _credit(
        database, suffix="a", invoice=invoice, issued="2026-08-10", cents=750, reason="goodwill"
    )
    _credit(
        database, suffix="b", invoice=invoice, issued="2026-08-11", cents=250, reason="price fix"
    )
    rows = credits_by_reason(database, since="2026-08-01", until="2026-08-31")
    assert [
        (row["reason"], row["notes"], row["amount_cents"], row["share_bp"]) for row in rows
    ] == [("goodwill", 1, 750, 7_500), ("price fix", 1, 250, 2_500)]


def test_a_month_is_the_month_of_issue(database: Database) -> None:
    invoice = _invoice(database)
    _credit(
        database, suffix="c", invoice=invoice, issued="2026-07-31", cents=500, reason="goodwill"
    )
    assert credits_by_reason(database, since="2026-08-01", until="2026-08-31") == []


def test_a_window_without_credits_is_empty(database: Database) -> None:
    assert credits_by_reason(database, since="2026-09-01", until="2026-09-30") == []
