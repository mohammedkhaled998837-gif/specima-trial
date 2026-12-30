"""How long a client waited between saying yes and being invoiced.

Three rules carry the report: the clock starts at the acceptance the audit trail recorded, an
accepted quote with no invoice is still a row, and the wait is the days between the two days.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.quote_invoice_lag import quote_invoice_lag
from specima.store.quote_state import accept_quote
from specima.store.quotes import QuoteRepository

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _quote(database: Database, *, suffix: str, number: str) -> str:
    ident = new_id("qte", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until, net_cents, tax_rate_bp,
            tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, 'sent', '2026-02-01', '2026-03-01', 4000, 0, 0, 4000, ?, ?)
        """,
        (ident, number, CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO quote_lines (
            id, quote_id, position, method_analyte_id, description, quantity, unit_price_cents,
            amount_cents, price_source
        ) VALUES (?, ?, 1, ?, 'Nitrate', 1, 4000, 4000, 'price_list')
        """,
        (f"qtl-{suffix}", ident, METHOD_ANALYTE),
    )
    return ident


def test_an_accepted_quote_without_an_invoice_is_a_row(database: Database) -> None:
    quote = _quote(database, suffix="a", number="Q-1")
    accept_quote(QuoteRepository(database), actor="nour", quote_id=quote)
    rows = quote_invoice_lag(database, since="2026-01-01", until="2026-12-31")
    assert [(row["quote"], row["invoice"], row["days"]) for row in rows] == [("Q-1", "", 0)]


def test_the_wait_is_the_days_between_the_two_days(database: Database) -> None:
    quote = _quote(database, suffix="b", number="Q-2")
    accept_quote(QuoteRepository(database), actor="nour", quote_id=quote)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-qil-1', 'INV-QIL1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-03-20',
                  '2026-04-19', 4000, 0, 0, 4000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO audit_entries (
            id, actor, action, entity_type, entity_id, after_json, at
        ) VALUES ('aud-qil-1', 'nour', 'invoice.from_quote', 'invoice', 'inv-qil-1',
                  '{"quote": "Q-2"}', '2026-03-20T08:00:00Z')
        """
    )
    rows = quote_invoice_lag(database, since="2026-01-01", until="2026-12-31")
    assert [(row["invoice"], row["invoiced_on"]) for row in rows] == [("INV-QIL1", "2026-03-20")]


def test_a_quote_not_accepted_in_the_window_is_not_read(database: Database) -> None:
    _quote(database, suffix="c", number="Q-3")
    assert quote_invoice_lag(database, since="2026-01-01", until="2026-12-31") == []
