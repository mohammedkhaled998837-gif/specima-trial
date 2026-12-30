"""How far each client's unapplied money would carry them, in days of their own billing."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.errors import InputError, NotFoundError
from specima.store.credit_cover import credit_cover
from specima.store.db import Database

NOW = format_instant(START)


def _payment(database: Database, *, reference: str, cents: int, on: str) -> None:
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method,
                              status, created_at)
        VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (f"pay-cc-{reference}", reference, CLIENT, on, cents, NOW),
    )


def _invoice(database: Database, *, number: str, cents: int, on: str) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-01-01', '2026-01-31', 'issued', ?, '2026-03-22', ?, 0, 0, ?, 0,
                  ?, ?)
        """,
        (f"inv-cc-{number}", number, CLIENT, on, cents, cents, NOW, NOW),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _payment(database, reference="CC-1", cents=10000, on="2026-02-01")
    _invoice(database, number="INV-CC1", cents=20000, on="2026-01-15")
    return database


def test_the_credit_is_measured_against_the_clients_own_billing(bench: Database) -> None:
    rows = credit_cover(bench, at="2026-03-14", days=90)
    assert len(rows) == 1
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["credit_cents"] == 10000
    assert rows[0]["billed_cents"] == 20000
    assert rows[0]["cover_days"] == 45


def test_billing_outside_the_trailing_window_does_not_cover_anything(bench: Database) -> None:
    rows = credit_cover(bench, at="2026-03-14", days=30)
    assert rows[0]["billed_cents"] == 0
    assert "cover_days" not in rows[0]


def test_a_client_with_no_credit_is_not_in_the_report(bench: Database) -> None:
    bench.execute("UPDATE payments SET status = 'reversed' WHERE reference = 'CC-1'")
    assert credit_cover(bench, at="2026-03-14") == []


def test_the_report_can_be_read_for_one_client(bench: Database) -> None:
    assert len(credit_cover(bench, at="2026-03-14", client_code="NW-1")) == 1


def test_an_unknown_client_is_refused(bench: Database) -> None:
    with pytest.raises(NotFoundError):
        credit_cover(bench, at="2026-03-14", client_code="XX-9")


def test_a_window_of_no_days_is_refused(bench: Database) -> None:
    with pytest.raises(InputError):
        credit_cover(bench, at="2026-03-14", days=0)
