"""The drafts and quotes that have been sitting long enough to be a decision."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.stale_drafts import stale_drafts

NOW = format_instant(START)


@pytest.fixture
def books(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-sd-1', 'INV-SD-1', ?, '2026-01-01', '2026-01-31', 'draft', '2026-02-01',
                '2026-03-03', 1000, 0, 0, 1000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-sd-2', 'INV-SD-2', ?, '2026-03-01', '2026-03-31', 'draft', '2026-03-13',
                '2026-04-12', 2000, 0, 0, 2000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO quotes (id, number, client_id, status, issue_date, valid_until, net_cents,
                            tax_rate_bp, tax_cents, total_cents, created_at, updated_at)
        VALUES ('quo-sd-1', 'Q-SD-1', ?, 'sent', '2026-01-15', '2026-02-15', 3000, 0, 0, 3000,
                ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    return database


def test_only_the_documents_older_than_the_age_are_listed(books: Database) -> None:
    rows = stale_drafts(books, at="2026-03-14", days=30)
    assert [row["number"] for row in rows] == ["Q-SD-1", "INV-SD-1"]


def test_each_row_carries_how_long_it_has_been_open(books: Database) -> None:
    rows = stale_drafts(books, at="2026-03-14", days=30)
    by_number = {row["number"]: row for row in rows}
    assert by_number["Q-SD-1"]["days_open"] == 58
    assert by_number["INV-SD-1"]["days_open"] == 41
    assert by_number["INV-SD-1"]["kind"] == "invoice"
    assert by_number["Q-SD-1"]["kind"] == "quote"


def test_a_short_age_brings_the_recent_draft_in(books: Database) -> None:
    rows = stale_drafts(books, at="2026-03-14", days=1)
    assert "INV-SD-2" in [row["number"] for row in rows]


def test_an_issued_invoice_is_not_a_draft(books: Database) -> None:
    books.execute("UPDATE invoices SET status = 'issued' WHERE number = 'INV-SD-1'")
    rows = stale_drafts(books, at="2026-03-14", days=30)
    assert "INV-SD-1" not in [row["number"] for row in rows]


def test_the_list_can_be_narrowed_to_one_account(books: Database) -> None:
    code = books.query_one("SELECT code FROM clients LIMIT 1")
    assert code is not None
    rows = stale_drafts(books, at="2026-03-14", days=30, client_code=str(code["code"]))
    assert [row["number"] for row in rows] == ["Q-SD-1", "INV-SD-1"]
