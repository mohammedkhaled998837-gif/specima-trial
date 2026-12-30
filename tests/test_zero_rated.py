"""What each account was billed with no tax on it.

Three rules carry the report: the zero-rated share is against everything the account was billed in
the window, an account with no zero-rated money still appears with a share of zero, and drafts and
voided invoices are left out because neither is a supply.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.zero_rated import zero_rated

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database, *, suffix: str, total: int, rate: int, client_id: str = CLIENT
) -> None:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    tax = total * rate // 10_000
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-10', '2026-03-12',
                  ?, ?, ?, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", client_id, total, rate, tax, total, NOW, NOW),
    )


def test_the_zero_rated_share_is_read_against_the_billing(database: Database) -> None:
    _invoice(database, suffix="a", total=4_000, rate=0)
    _invoice(database, suffix="b", total=6_000, rate=1_400)
    rows = zero_rated(database, since="2026-02-01", until="2026-02-28")
    assert [
        (row["zero_rated_cents"], row["taxed_cents"], row["zero_rated_bp"]) for row in rows
    ] == [(4_000, 6_000, 4_000)]


def test_an_account_with_no_zero_rated_money_shows_a_share_of_zero(database: Database) -> None:
    _invoice(database, suffix="c", total=6_000, rate=1_400)
    rows = zero_rated(database, since="2026-02-01", until="2026-02-28")
    assert [(row["zero_rated_cents"], row["zero_rated_bp"]) for row in rows] == [(0, 0)]


def test_each_account_keeps_its_own_rate(database: Database) -> None:
    second = ClientRepository(database).create(actor="nour", code="ZR-2", name="Exempt Ltd")
    _invoice(database, suffix="d", total=1_000, rate=1_400)
    _invoice(database, suffix="e", total=9_000, rate=0, client_id=second.id)
    rows = zero_rated(database, since="2026-02-01", until="2026-02-28")
    assert [row["client"] for row in rows] == ["ZR-2", "NW-1"]


def test_a_window_without_invoices_says_nothing(database: Database) -> None:
    assert zero_rated(database, since="2026-08-01", until="2026-08-31") == []
