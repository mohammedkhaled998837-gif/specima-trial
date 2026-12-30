"""What share of each account's billing was given up on.

Three rules carry the report: the written share is against what the same account was billed in the
same window, an account that was only written off still appears, and a window with neither is empty.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.writeoff_share import writeoff_share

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


def test_the_written_share_is_read_against_the_billing(database: Database) -> None:
    _invoice(database, suffix="a", total=10_000, issued="2026-02-10")
    lost = _invoice(database, suffix="b", total=40_000, issued="2026-02-11")
    BillingRepository(database).write_off(
        actor="nour", invoice_id=lost, reason="client gone", issued_on="2026-02-20"
    )
    rows = writeoff_share(database, since="2026-02-01", until="2026-02-28")
    assert [(row["invoiced_cents"], row["written_cents"], row["written_bp"]) for row in rows] == [
        (50_000, 40_000, 8_000)
    ]
    assert rows[0]["writeoffs"] == 1


def test_an_account_only_written_off_still_appears(database: Database) -> None:
    lost = _invoice(database, suffix="c", total=5_000, issued="2026-01-10")
    BillingRepository(database).write_off(
        actor="nour", invoice_id=lost, reason="uncollectable", issued_on="2026-02-05"
    )
    rows = writeoff_share(database, since="2026-02-01", until="2026-02-28")
    assert [(row["invoiced_cents"], row["written_cents"]) for row in rows] == [(0, 5_000)]


def test_a_window_with_nothing_says_nothing(database: Database) -> None:
    _invoice(database, suffix="d", total=5_000, issued="2026-05-10")
    assert writeoff_share(database, since="2026-02-01", until="2026-02-28") == []
