"""The shape of the invoice book: counts and value per size band, month by month.

Three rules carry the report: a draft and a voided invoice are not in the book, each invoice lands
in exactly one band, and the bands of a month add up to the whole month.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.invoice_size import invoice_size

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database, *, suffix: str, total: int, month: str, status: str = "issued"
) -> None:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            ident,
            f"INV-{suffix}",
            CLIENT,
            f"{month}-01",
            f"{month}-28",
            status,
            f"{month}-05",
            f"{month}-28",
            total,
            total,
            NOW,
            NOW,
        ),
    )


def test_the_bands_split_a_month_and_add_up(database: Database) -> None:
    _invoice(database, suffix="a", total=80_000, month="2026-10")
    _invoice(database, suffix="b", total=300_000, month="2026-10")
    _invoice(database, suffix="c", total=3_000_000, month="2026-10")
    rows = invoice_size(database, since="2026-10-01", until="2026-10-31")
    assert [(row["bucket"], row["invoices"]) for row in rows] == [
        ("under 1k", 1),
        ("1k-5k", 1),
        ("20k+", 1),
    ]
    assert sum(row["share_bp"] for row in rows) == 10_000


def test_a_draft_and_a_voided_invoice_stay_out_of_the_book(database: Database) -> None:
    _invoice(database, suffix="d", total=80_000, month="2026-10", status="draft")
    _invoice(database, suffix="e", total=80_000, month="2026-10", status="void")
    assert invoice_size(database, since="2026-10-01", until="2026-10-31") == []


def test_the_window_bounds_the_months(database: Database) -> None:
    _invoice(database, suffix="f", total=80_000, month="2026-09")
    _invoice(database, suffix="g", total=80_000, month="2026-11")
    rows = invoice_size(database, since="2026-10-01", until="2026-10-31")
    assert rows == []
