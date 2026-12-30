"""What kind of work came in, and what each kind was worth."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.matrix_mix import matrix_mix


@pytest.fixture
def bench(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-mm-1', 'INV-MM-1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 6600, 0, 0, 6600, 0, '2026-03-20T09:00:00Z',
                '2026-03-20T09:00:00Z')
        """,
        (CLIENT,),
    )
    for index, matrix in enumerate(["soil", "soil", "drinking_water"], start=1):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, ?, '2026-03-01T07:00:00Z', '2026-03-02T09:00:00Z', 'released',
                    '2026-03-02T09:00:00Z', '2026-03-09T09:00:00Z')
            """,
            (f"smp-mm-{index}", f"S-MM{index}", CLIENT, matrix),
        )
        test_id = f"tst-mm-{index}"
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at,
                                      due_at, price_cents, rush)
            VALUES (?, ?, ?, 'released', '2026-03-02T09:00:00Z', '2026-03-07T09:00:00Z',
                    3300, 0)
            """,
            (test_id, f"smp-mm-{index}", METHOD_ANALYTE),
        )
        database.execute(
            """
            INSERT INTO invoice_lines (id, invoice_id, position, kind, description,
                                       sample_test_id, quantity, unit_price_cents, amount_cents)
            VALUES (?, 'inv-mm-1', ?, 'test', 'test', ?, 1, 3300, 3300)
            """,
            (f"lin-mm-{index}", index, test_id),
        )
    return database


def test_each_matrix_carries_its_own_tests_and_money(bench: Database) -> None:
    rows = matrix_mix(bench, since="2026-03-01", until="2026-03-31")
    by_matrix = {row["matrix"]: row for row in rows}
    assert by_matrix["soil"]["samples"] == 2
    assert by_matrix["soil"]["tests"] == 2
    assert by_matrix["soil"]["tests_per_sample"] == 1.0
    assert by_matrix["soil"]["billed_cents"] == 6600
    assert by_matrix["soil"]["share_bp"] == 6666
    assert by_matrix["drinking_water"]["share_bp"] == 3333


def test_the_matrix_that_earned_most_comes_first(bench: Database) -> None:
    rows = matrix_mix(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["matrix"] == "soil"


def test_a_window_with_no_intake_is_empty(bench: Database) -> None:
    assert matrix_mix(bench, since="2026-09-01", until="2026-09-30") == []
