"""What each month billed, credited and received.

Three documents, three dates, one row per month: the test that matters is that a month with
only one kind of movement still appears, and that a voided invoice and a reversed payment
are not counted as money.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.cashflow import cashflow
from specima.store.db import Database
from specima.store.migrations import apply_migrations

START = datetime(2026, 6, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    now = format_instant(START)
    handle.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline', 0, 30, ?, ?)
        """,
        (CLIENT, now, now),
    )
    yield handle
    handle.close()


def _invoice(
    database: Database, *, suffix: str, issued: str, total: int, status: str = "issued"
) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda n: suffix.encode()[:1] * n)
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-01-01', '2026-01-31', ?, ?, ?, ?, 0, 0, ?, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, status, issued, issued, total, total, now, now),
    )
    return invoice_id


def _payment(
    database: Database, *, suffix: str, on: str, amount: int, status: str = "received"
) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'bank_transfer', ?, ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda n: suffix.encode()[:1] * n),
            f"PAY-{suffix}",
            CLIENT,
            on,
            amount,
            status,
            format_instant(START),
        ),
    )


def test_each_month_carries_what_moved_in_it(database: Database) -> None:
    _invoice(database, suffix="A", issued="2026-04-10", total=10000)
    _invoice(database, suffix="B", issued="2026-05-10", total=5000)
    _payment(database, suffix="A", on="2026-05-02", amount=10000)
    rows = cashflow(database, since="2026-04-01", until="2026-06-30")
    assert [row["month"] for row in rows] == ["2026-04", "2026-05"]
    assert rows[0] == {
        "month": "2026-04",
        "invoiced_cents": 10000,
        "credited_cents": 0,
        "received_cents": 0,
        "net_cents": 0,
    }
    assert rows[1]["invoiced_cents"] == 5000
    assert rows[1]["received_cents"] == 10000
    assert rows[1]["net_cents"] == 10000


def test_a_voided_invoice_and_a_reversed_payment_are_not_money(database: Database) -> None:
    _invoice(database, suffix="V", issued="2026-04-10", total=10000, status="void")
    _payment(database, suffix="R", on="2026-04-20", amount=5000, status="reversed")
    assert cashflow(database, since="2026-04-01", until="2026-06-30") == []


def test_a_credit_note_reduces_the_month_it_was_issued_in(database: Database) -> None:
    invoice_id = _invoice(database, suffix="A", issued="2026-04-10", total=10000)
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, net_cents, tax_cents,
            issued_on, created_at
        ) VALUES (?, 'CRN-1', ?, 'goodwill', 2000, 2000, 0, '2026-05-05', ?)
        """,
        (
            new_id("crn", clock=CLOCK, random_source=lambda n: b"\x07" * n),
            invoice_id,
            format_instant(START),
        ),
    )
    rows = cashflow(database, since="2026-04-01", until="2026-06-30")
    may = [row for row in rows if row["month"] == "2026-05"]
    assert may[0]["credited_cents"] == 2000
    assert may[0]["net_cents"] == -2000


def test_a_reversed_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        cashflow(database, since="2026-06-30", until="2026-04-01")
