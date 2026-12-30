"""How each account's billing moved from one quarter to the next.

Three rules carry the report: the comparison is against the account's own previous quarter in the
window, the change is in basis points of that quarter, and a first quarter carries no comparison
rather than a zero.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.client_growth import client_growth
from specima.store.clients import ClientRepository
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database, *, suffix: str, total: int, issued: str, client_id: str = CLIENT
) -> None:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            client_id,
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


def test_each_quarter_is_compared_with_the_one_before(database: Database) -> None:
    _invoice(database, suffix="a", total=40_000, issued="2026-01-10")
    _invoice(database, suffix="b", total=30_000, issued="2026-04-10")
    rows = client_growth(database, since="2026-01-01", until="2026-06-30")
    assert [row["quarter"] for row in rows] == ["2026-Q1", "2026-Q2"]
    assert rows[0]["change_bp"] is None
    assert rows[1]["previous_cents"] == 40_000
    assert rows[1]["change_bp"] == -2500


def test_a_rise_reads_as_a_positive_change(database: Database) -> None:
    _invoice(database, suffix="c", total=10_000, issued="2026-01-10")
    _invoice(database, suffix="d", total=12_000, issued="2026-04-10")
    rows = client_growth(database, since="2026-01-01", until="2026-06-30")
    assert rows[1]["change_bp"] == 2000


def test_each_account_keeps_its_own_history(database: Database) -> None:
    second = ClientRepository(database).create(actor="nour", code="GR-2", name="Growing Ltd")
    _invoice(database, suffix="e", total=40_000, issued="2026-01-10")
    _invoice(database, suffix="f", total=5_000, issued="2026-04-10", client_id=second.id)
    rows = client_growth(database, since="2026-01-01", until="2026-06-30")
    second_rows = [row for row in rows if row["client"] == "GR-2"]
    assert second_rows[0]["change_bp"] is None


def test_a_quarter_without_invoices_is_not_invented(database: Database) -> None:
    _invoice(database, suffix="g", total=10_000, issued="2026-01-10")
    _invoice(database, suffix="h", total=12_000, issued="2026-07-10")
    rows = client_growth(database, since="2026-01-01", until="2026-09-30")
    assert [row["quarter"] for row in rows] == ["2026-Q1", "2026-Q3"]
