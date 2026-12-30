"""What the rush surcharge was worth, per account and month.

Three rules carry the report: only the rush line is the premium, the ordinary lines are the base it
is a share of, and a month with no premium still shows the account with a share of zero.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.rush_revenue import rush_revenue

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, lines: list[tuple[str, int]]) -> None:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    total = sum(amount for _, amount in lines)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-10', '2026-03-12',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, total, total, NOW, NOW),
    )
    for position, (kind, amount) in enumerate(lines, start=1):
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, quantity, unit_price_cents,
                amount_cents
            ) VALUES (?, ?, ?, ?, 'Nitrate', 1, ?, ?)
            """,
            (f"inl-{suffix}-{position}", ident, position, kind, amount, amount),
        )


def test_the_premium_is_read_against_the_ordinary_billing(database: Database) -> None:
    _invoice(database, suffix="a", lines=[("test", 8_000), ("rush", 2_000)])
    rows = rush_revenue(database, since="2026-02-01", until="2026-02-28")
    assert [(row["base_cents"], row["rush_cents"], row["rush_bp"]) for row in rows] == [
        (8_000, 2_000, 2_000)
    ]


def test_a_month_without_rush_shows_a_share_of_zero(database: Database) -> None:
    _invoice(database, suffix="b", lines=[("test", 5_000)])
    rows = rush_revenue(database, since="2026-02-01", until="2026-02-28")
    assert [(row["rush_cents"], row["rush_bp"]) for row in rows] == [(0, 0)]


def test_a_window_without_invoices_says_nothing(database: Database) -> None:
    assert rush_revenue(database, since="2026-08-01", until="2026-08-31") == []
