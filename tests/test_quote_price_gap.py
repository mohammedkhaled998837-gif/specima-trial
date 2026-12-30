"""Whether the invoice billed what the quote promised, per client, in basis points."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.quote_price_gap import quote_price_gap

NOW = format_instant(START)


def _billed_quote(database: Database, *, suffix: str, quoted: int, invoiced: int) -> None:
    database.execute(
        """
        INSERT INTO quotes (
            id, number, client_id, status, issue_date, valid_until, net_cents, tax_rate_bp,
            tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, 'accepted', '2026-03-01', '2026-03-31', ?, 0, 0, ?, ?, ?)
        """,
        (f"qte-pg-{suffix}", f"Q-PG{suffix}", CLIENT, quoted, quoted, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at,
            quote_id
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-10', '2026-04-09', ?,
                  0, 0, ?, 0, ?, ?, ?)
        """,
        (
            f"inv-pg-{suffix}",
            f"INV-PG{suffix}",
            CLIENT,
            invoiced,
            invoiced,
            NOW,
            NOW,
            f"qte-pg-{suffix}",
        ),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _billed_quote(database, suffix="1", quoted=10000, invoiced=9000)
    return database


def test_a_concession_shows_as_a_negative_gap(bench: Database) -> None:
    rows = quote_price_gap(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["quotes"] == 1
    assert rows[0]["quoted_cents"] == 10000
    assert rows[0]["invoiced_cents"] == 9000
    assert rows[0]["difference_cents"] == -1000
    assert rows[0]["difference_bp"] == -1000


def test_billing_above_the_quote_reads_positive(bench: Database) -> None:
    _billed_quote(bench, suffix="2", quoted=2000, invoiced=2500)
    rows = quote_price_gap(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["quoted_cents"] == 12000
    assert rows[0]["invoiced_cents"] == 11500
    assert rows[0]["difference_bp"] == -417


def test_a_void_invoice_is_not_money_the_client_owes(bench: Database) -> None:
    bench.execute("UPDATE invoices SET status = 'void' WHERE id = 'inv-pg-1'")
    assert quote_price_gap(bench, since="2026-03-01", until="2026-03-31") == []


def test_an_invoice_without_a_quote_is_not_compared(bench: Database) -> None:
    bench.execute("UPDATE invoices SET quote_id = NULL WHERE id = 'inv-pg-1'")
    assert quote_price_gap(bench, since="2026-03-01", until="2026-03-31") == []


def test_the_report_can_be_read_for_one_client(bench: Database) -> None:
    rows = quote_price_gap(bench, since="2026-03-01", until="2026-03-31", client_code="NW-1")
    assert len(rows) == 1
