"""Whether more of the money arrives by card than it did a year ago."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.card_share_pace import card_share_pace
from specima.store.db import Database

NOW = format_instant(START)


def _payment(database: Database, *, suffix: str, on: str, cents: int, method: str) -> None:
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'received', ?)
        """,
        (f"pay-csp-{suffix}", f"R-CSP-{suffix}", CLIENT, on, cents, method, NOW),
    )


@pytest.fixture
def book(database: Database) -> Database:
    _payment(database, suffix="a", on="2025-03-04", cents=2500, method="card")
    _payment(database, suffix="b", on="2025-03-05", cents=7500, method="bank_transfer")
    _payment(database, suffix="c", on="2026-03-04", cents=5000, method="card")
    _payment(database, suffix="d", on="2026-03-06", cents=5000, method="bank_transfer")
    return database


def test_the_month_reads_the_card_share_against_last_year(book: Database) -> None:
    rows = card_share_pace(book, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["month"] == "2026-03"
    assert row["receipts"] == 10_000
    assert row["card_cents"] == 5000
    assert row["share_bp"] == 5000
    assert row["prior_share_bp"] == 2500
    assert row["change_bp"] == 2500


def test_a_reversed_payment_is_not_money_that_arrived(book: Database) -> None:
    book.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-csp-e', 'R-CSP-e', ?, '2026-03-07', 9000, 'card', 'reversed', ?)
        """,
        (CLIENT, NOW),
    )
    rows = card_share_pace(book, since="2026-03-01", until="2026-03-31")
    assert rows[0]["card_cents"] == 5000
    assert rows[0]["share_bp"] == 5000


def test_a_month_with_no_receipts_last_year_has_no_change(book: Database) -> None:
    _payment(book, suffix="f", on="2026-08-04", cents=4000, method="card")
    rows = card_share_pace(book, since="2026-08-01", until="2026-08-31")
    assert rows[0]["prior_receipts"] == 0
    assert rows[0]["prior_share_bp"] == 0
    assert "change_bp" not in rows[0]
