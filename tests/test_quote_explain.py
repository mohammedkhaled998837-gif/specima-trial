"""One quote's arithmetic, and what became of it."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.errors import NotFoundError
from specima.store.db import Database
from specima.store.quote_explain import quote_explain

NOW = format_instant(START)


@pytest.fixture
def offered(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO quotes (id, number, client_id, status, issue_date, valid_until, net_cents,
                            tax_rate_bp, tax_cents, total_cents, created_at, updated_at)
        VALUES ('quo-xp-1', 'Q-XP-1', ?, 'accepted', '2026-03-01', '2026-03-31', 6600, 1400, 924,
                7524, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO quote_lines (id, quote_id, position, method_analyte_id, description, quantity,
                                unit_price_cents, amount_cents, price_source)
        VALUES ('qln-xp-1', 'quo-xp-1', 1, ?, 'nitrate by IC', 2, 3300, 6600, 'price_list')
        """,
        (METHOD_ANALYTE,),
    )
    return database


def test_the_quote_carries_its_lines_and_arithmetic(offered: Database) -> None:
    answer = quote_explain(offered, number="Q-XP-1")
    assert answer["status"] == "accepted"
    assert answer["total_cents"] == 7524
    assert answer["lines"][0]["quantity"] == 2
    assert answer["lines"][0]["price_source"] == "price_list"
    assert answer["lines"][0]["analyte"]
    assert answer["invoices"] == []


def test_the_invoice_that_carried_the_quoted_work_is_named(offered: Database) -> None:
    offered.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-qxp-1', 'S-QXP1', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released',
                ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    offered.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-qxp-1', 'smp-qxp-1', ?, 'released', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    offered.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-qxp-1', 'INV-QXP-1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 3300, 1400, 462, 3762, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    offered.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, sample_test_id,
                                  quantity, unit_price_cents, amount_cents)
        VALUES ('inl-qxp-1', 'inv-qxp-1', 1, 'test', 'S-QXP1 nitrate', 'tst-qxp-1', 1, 3300,
                3300)
        """
    )
    answer = quote_explain(offered, number="Q-XP-1")
    assert [row["number"] for row in answer["invoices"]] == ["INV-QXP-1"]


def test_an_unknown_number_is_refused(offered: Database) -> None:
    with pytest.raises(NotFoundError):
        quote_explain(offered, number="Q-NOPE")
