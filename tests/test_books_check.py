"""Whether the books add up, rather than whether the file is sound."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.books_check import check_books
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def billed(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-bk-1', 'INV-BK-1', ?, '2026-03-01', '2026-03-31', 'paid', '2026-03-20',
                '2026-04-19', 1000, 1400, 140, 1140, 1140, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, quantity,
                                  unit_price_cents, amount_cents)
        VALUES ('inl-bk-1', 'inv-bk-1', 1, 'test', 'S-BK1 nitrate', 1, 1000, 1000)
        """,
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-bk-1', 'R-BK-1', ?, '2026-03-25', 1140, 'cash', 'allocated', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('pal-bk-1', 'pay-bk-1', 'inv-bk-1', 1140, ?)
        """,
        (NOW,),
    )
    return database


def _findings(rows: list[dict[str, object]]) -> dict[str, int]:
    return {str(row["check"]): int(str(row["findings"])) for row in rows}


def test_a_clean_book_has_no_findings(billed: Database) -> None:
    assert set(_findings(check_books(billed)).values()) == {0}


def test_an_invoice_whose_total_is_wrong_is_named(billed: Database) -> None:
    billed.execute("UPDATE invoices SET total_cents = 9999")
    rows = check_books(billed)
    assert _findings(rows)["invoice total"] == 1
    examples = next(row for row in rows if row["check"] == "invoice total")["examples"]
    assert "INV-BK-1" in str(examples)


def test_a_paid_figure_that_disagrees_with_the_allocations_is_named(billed: Database) -> None:
    billed.execute("UPDATE invoices SET paid_cents = 500")
    assert _findings(check_books(billed))["paid against allocations"] == 1


def test_a_payment_applied_twice_over_is_named(billed: Database) -> None:
    billed.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES ('pal-bk-2', 'pay-bk-1', 'inv-bk-1', 1140, ?)
        """,
        (NOW,),
    )
    assert _findings(check_books(billed))["payment applied twice over"] == 1


def test_a_released_result_on_an_open_test_is_named(billed: Database) -> None:
    billed.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-bk-1', 'S-BK1', ?, 'groundwater', '2026-03-14T07:00:00Z', 'in_testing',
                ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    billed.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-bk-1', 'smp-bk-1', ?, 'resulted', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    billed.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-bk-1', 'tst-bk-1', '1.1', 'none', 1, '2026-03-15T09:00:00Z', 'hala',
                'released')
        """
    )
    assert _findings(check_books(billed))["released result on an open test"] == 1
