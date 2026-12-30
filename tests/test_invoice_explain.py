"""One invoice's arithmetic, in one place."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.errors import NotFoundError
from specima.store.db import Database
from specima.store.invoice_explain import invoice_explain

NOW = format_instant(START)


@pytest.fixture
def billed(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-xp-1', 'INV-XP-1', ?, '2026-03-01', '2026-03-31', 'part_paid', '2026-03-20',
                '2026-04-19', 10000, 1400, 1400, 11400, 5000, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, quantity,
                                  unit_price_cents, amount_cents)
        VALUES ('inl-xp-1', 'inv-xp-1', 1, 'test', 'S-XP1 nitrate', 1, 6000, 6000)
        """,
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, quantity,
                                  unit_price_cents, amount_cents)
        VALUES ('inl-xp-2', 'inv-xp-1', 2, 'rush', 'rush premium', 1, 4000, 4000)
        """,
    )
    database.execute(
        """
        INSERT INTO credit_notes (id, number, invoice_id, reason, amount_cents, issued_on,
                                  created_at)
        VALUES ('cre-xp-1', 'CN-XP-1', 'inv-xp-1', 'late delivery', 1000, '2026-03-25', ?)
        """,
        (NOW,),
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-xp-1', 'R-XP-1', ?, '2026-03-28', 5000, 'bank_transfer', 'allocated', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('pal-xp-1', 'pay-xp-1', 'inv-xp-1', 5000, ?)
        """,
        (NOW,),
    )
    return database


def test_the_arithmetic_adds_up(billed: Database) -> None:
    answer = invoice_explain(billed, number="INV-XP-1")
    assert answer["net_cents"] == 10000
    assert answer["tax_cents"] == 1400
    assert answer["total_cents"] == 11400
    assert answer["credited_cents"] == 1000
    assert answer["settled_cents"] == 5000
    assert answer["outstanding_cents"] == 5400


def test_the_parts_are_listed_with_their_names(billed: Database) -> None:
    answer = invoice_explain(billed, number="INV-XP-1")
    assert [line["position"] for line in answer["lines"]] == [1, 2]
    assert answer["credits"][0]["number"] == "CN-XP-1"
    assert answer["payments"][0]["reference"] == "R-XP-1"
    assert answer["payments"][0]["method"] == "bank_transfer"


def test_an_invoice_with_no_credits_or_payments_owes_its_total(billed: Database) -> None:
    billed.execute("DELETE FROM payment_allocations")
    billed.execute("DELETE FROM credit_notes")
    answer = invoice_explain(billed, number="INV-XP-1")
    assert answer["credited_cents"] == 0
    assert answer["settled_cents"] == 0
    assert answer["outstanding_cents"] == 11400


def test_an_unknown_number_is_refused(billed: Database) -> None:
    with pytest.raises(NotFoundError):
        invoice_explain(billed, number="INV-NOPE")
