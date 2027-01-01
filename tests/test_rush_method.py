"""What the rush premium is worth, method by method."""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.rush_method import rush_method
from specima.store.testing import TestRepository


def _sample(database: Database, index: int) -> str:
    stamp = f"2026-03-1{index}T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES (?, ?, ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (f"s-rm-{index}", f"S-RM{index}", CLIENT, stamp, stamp, stamp, stamp),
    )
    return f"s-rm-{index}"


def _billed(database: Database, test_id: str, amount: int) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-rm', 'INV-RM', ?, '2026-03-01', '2026-03-31', 'issued', '2026-04-01',
                  '2026-05-01', ?, 0, 0, ?, 0, ?, ?)
        """,
        (CLIENT, amount, amount, "2026-04-01T00:00:00Z", "2026-04-01T00:00:00Z"),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-rm', 'inv-rm', 1, 'test', 'Released test', ?, 1, ?, ?)
        """,
        (test_id, amount, amount),
    )


def test_the_premium_is_the_line_less_the_price(database: Database) -> None:
    repo = TestRepository(database)
    rushed = repo.order_test(
        actor="nour", sample_id=_sample(database, 1), method_analyte_id=METHOD_ANALYTE, rush=True
    )
    repo.order_test(actor="nour", sample_id=_sample(database, 2), method_analyte_id=METHOD_ANALYTE)
    _billed(database, rushed.id, 3000)
    rows = rush_method(database, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["method"] == "IC-NO3"
    assert rows[0]["tests"] == 2
    assert rows[0]["rush_tests"] == 1
    assert rows[0]["rush_bp"] == 5000
    assert rows[0]["premium_cents"] == 0
    april = rush_method(database, since="2026-04-01", until="2026-04-30")
    assert april[0]["tests"] == 0
    assert april[0]["premium_cents"] == 500


def test_a_window_with_no_order_is_empty(database: Database) -> None:
    assert rush_method(database, since="2026-09-01", until="2026-09-30") == []
