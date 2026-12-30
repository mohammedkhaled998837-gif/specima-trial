"""The credits a window gave back, and what they reversed.

A credit note is money leaving without cash moving, so the report has to exclude the one
case that is not a give-back - a credit against a cancelled invoice - and keep the reason,
which is the only part an accountant can act on.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.credit_report import credit_notes_in_window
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


def _invoice(database: Database, *, suffix: str, status: str = "issued") -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda n: suffix.encode()[:1] * n)
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-05-01', '2026-05-31', ?, '2026-05-31', '2026-06-30',
                  10000, 0, 0, 10000, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, status, now, now),
    )
    return invoice_id


def _credit(
    database: Database, *, invoice_id: str, number: str, on: str, amount: int, reason: str
) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, net_cents, tax_cents,
            issued_on, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (
            new_id("crn", clock=CLOCK, random_source=lambda n: number[-1:].encode() * n),
            number,
            invoice_id,
            reason,
            amount,
            amount,
            on,
            format_instant(START),
        ),
    )


def test_the_credits_of_a_window_carry_their_reason(database: Database) -> None:
    first = _invoice(database, suffix="A")
    second = _invoice(database, suffix="B")
    _credit(
        database, invoice_id=first, number="CRN-1", on="2026-06-05", amount=2000, reason="re-run"
    )
    _credit(
        database, invoice_id=second, number="CRN-2", on="2026-06-20", amount=1500, reason="goodwill"
    )
    rows = credit_notes_in_window(database, since="2026-06-01", until="2026-06-30")
    assert [row["number"] for row in rows] == ["CRN-1", "CRN-2"]
    assert [row["reason"] for row in rows] == ["re-run", "goodwill"]
    assert sum(row["amount_cents"] for row in rows) == 3500
    assert rows[0]["invoice"] == "INV-A"


def test_a_credit_on_a_cancelled_invoice_is_not_a_give_back(database: Database) -> None:
    voided = _invoice(database, suffix="V", status="void")
    _credit(
        database, invoice_id=voided, number="CRN-9", on="2026-06-05", amount=500, reason="cancelled"
    )
    assert credit_notes_in_window(database, since="2026-06-01", until="2026-06-30") == []


def test_the_window_is_bounded_on_both_days(database: Database) -> None:
    invoice_id = _invoice(database, suffix="A")
    _credit(
        database, invoice_id=invoice_id, number="CRN-1", on="2026-06-01", amount=100, reason="first"
    )
    _credit(
        database, invoice_id=invoice_id, number="CRN-2", on="2026-06-30", amount=100, reason="last"
    )
    rows = credit_notes_in_window(database, since="2026-06-01", until="2026-06-30")
    assert [row["reason"] for row in rows] == ["first", "last"]


def test_one_clients_credits_can_be_asked_for(database: Database) -> None:
    invoice_id = _invoice(database, suffix="A")
    _credit(
        database, invoice_id=invoice_id, number="CRN-1", on="2026-06-05", amount=100, reason="mine"
    )
    assert credit_notes_in_window(
        database, since="2026-06-01", until="2026-06-30", client_code="nw-1"
    )


def test_a_reversed_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        credit_notes_in_window(database, since="2026-06-30", until="2026-06-01")
