"""What the quotes gave away against the catalog price of the same work.

Three rules carry the report: only quotes the client saw are read, the catalog side is priced from
the method-analyte pair rather than from the quoted line, and a quote above the catalog reads as a
negative concession.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.quote_concession import quote_concession

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _quote(
    database: Database,
    *,
    suffix: str,
    unit_price: int,
    quantity: int = 1,
    status: str = "sent",
    issue_date: str = "2026-10-02",
) -> None:
    quote_id = new_id("qte", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    amount = unit_price * quantity
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until, net_cents, tax_rate_bp,
            tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, '2026-10-31', ?, 0, 0, ?, ?, ?)
        """,
        (quote_id, f"Q-{suffix}", CLIENT, status, issue_date, amount, amount, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO quote_lines (
            id, quote_id, position, method_analyte_id, description, quantity, unit_price_cents,
            amount_cents, price_source
        ) VALUES (?, ?, 1, ?, 'Nitrate', ?, ?, ?, 'price_list')
        """,
        (f"qtl-{suffix}", quote_id, METHOD_ANALYTE, quantity, unit_price, amount),
    )


def test_a_quote_under_the_catalog_reads_as_a_concession(database: Database) -> None:
    _quote(database, suffix="a", unit_price=2000, quantity=2)
    rows = quote_concession(database, since="2026-10-01", until="2026-10-31")
    assert [(row["catalog_cents"], row["quoted_cents"]) for row in rows] == [(5000, 4000)]
    assert rows[0]["concession_bp"] == 2000
    assert rows[0]["lines"] == 1


def test_a_quote_above_the_catalog_reads_as_a_negative_concession(database: Database) -> None:
    _quote(database, suffix="b", unit_price=3000)
    rows = quote_concession(database, since="2026-10-01", until="2026-10-31")
    assert rows[0]["concession_cents"] == -500
    assert rows[0]["concession_bp"] == -2000


def test_a_draft_quote_is_not_read(database: Database) -> None:
    _quote(database, suffix="c", unit_price=2000, status="draft")
    assert quote_concession(database, since="2026-10-01", until="2026-10-31") == []


def test_a_quote_outside_the_window_is_not_read(database: Database) -> None:
    _quote(database, suffix="d", unit_price=2000, issue_date="2026-09-02")
    assert quote_concession(database, since="2026-10-01", until="2026-10-31") == []
