"""Why debts were given up on, month by month.

Three rules carry the report: write-offs are grouped by the month they were dated in and the reason
the credit note carries, the money of each group is the sum of what it cleared, and a write-off with
no reason is grouped rather than dropped.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.writeoff_reasons import UNRECORDED, writeoff_reasons

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, total: int, issued: str) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, issued, issued, issued, issued, total, total, NOW, NOW),
    )
    return ident


def test_the_same_reason_in_a_month_is_one_row(database: Database) -> None:
    first = _invoice(database, suffix="a", total=4_000, issued="2026-02-01")
    second = _invoice(database, suffix="b", total=6_000, issued="2026-02-02")
    billing = BillingRepository(database)
    billing.write_off(actor="nour", invoice_id=first, reason="gone", issued_on="2026-02-10")
    billing.write_off(actor="nour", invoice_id=second, reason="gone", issued_on="2026-02-11")
    rows = writeoff_reasons(database, since="2026-02-01", until="2026-02-28")
    assert [(row["reason"], row["writeoffs"], row["written_cents"]) for row in rows] == [
        ("gone", 2, 10_000)
    ]


def test_different_reasons_stay_apart(database: Database) -> None:
    first = _invoice(database, suffix="c", total=4_000, issued="2026-02-01")
    second = _invoice(database, suffix="d", total=6_000, issued="2026-02-02")
    billing = BillingRepository(database)
    billing.write_off(actor="nour", invoice_id=first, reason="gone", issued_on="2026-02-10")
    billing.write_off(actor="nour", invoice_id=second, reason="disputed", issued_on="2026-02-11")
    rows = writeoff_reasons(database, since="2026-02-01", until="2026-02-28")
    assert [(row["reason"], row["written_cents"]) for row in rows] == [
        ("disputed", 6_000),
        ("gone", 4_000),
    ]


def test_a_month_without_writeoffs_says_nothing(database: Database) -> None:
    assert writeoff_reasons(database, since="2026-08-01", until="2026-08-31") == []
    assert UNRECORDED == "no reason recorded"
