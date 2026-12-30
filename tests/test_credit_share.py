"""How much of each account's quarter came back as a credit note.

Three rules carry the report: a credit note is counted in the quarter it was issued in, the share
is against what the same account was invoiced in that quarter, and a credit with no invoice in the
window still appears with a base of zero.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.credit_share import credit_share
from specima.store.db import Database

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


def _credit(database: Database, *, invoice_id: str, amount: int, issued: str, suffix: str) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, issued_on, created_at
        ) VALUES (?, ?, ?, 'retest', ?, ?, ?)
        """,
        (f"crn-{suffix}", f"CR-{suffix}", invoice_id, amount, issued, NOW),
    )


def test_the_credited_share_is_read_against_the_quarter(database: Database) -> None:
    first = _invoice(database, suffix="a", total=10_000, issued="2026-01-10")
    _invoice(database, suffix="b", total=10_000, issued="2026-02-10")
    _credit(database, invoice_id=first, amount=2_000, issued="2026-03-05", suffix="1")
    rows = credit_share(database, since="2026-01-01", until="2026-03-31")
    assert [(row["invoiced_cents"], row["credited_cents"], row["credited_bp"]) for row in rows] == [
        (20_000, 2_000, 1_000)
    ]
    assert rows[0]["notes"] == 1


def test_a_credit_in_the_next_quarter_is_counted_there(database: Database) -> None:
    first = _invoice(database, suffix="c", total=10_000, issued="2026-01-10")
    _credit(database, invoice_id=first, amount=1_000, issued="2026-04-02", suffix="2")
    rows = credit_share(database, since="2026-01-01", until="2026-06-30")
    assert [(row["quarter"], row["credited_cents"]) for row in rows] == [
        ("2026-Q1", 0),
        ("2026-Q2", 1_000),
    ]


def test_a_credit_without_billing_still_appears(database: Database) -> None:
    first = _invoice(database, suffix="d", total=10_000, issued="2025-12-10")
    _credit(database, invoice_id=first, amount=500, issued="2026-02-02", suffix="3")
    rows = credit_share(database, since="2026-01-01", until="2026-03-31")
    assert [(row["invoiced_cents"], row["credited_cents"]) for row in rows] == [(0, 500)]


def test_a_window_with_neither_says_nothing(database: Database) -> None:
    assert credit_share(database, since="2026-08-01", until="2026-08-31") == []
