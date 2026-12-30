"""What was given up on, and what it cost.

A write-off is the decision that a debt will not be paid, so the tests that matter are the
ones that keep it apart from a plain credit note, that read the amount the write-off
cleared rather than the invoice total, and that honour the window and the client.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import NotFoundError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.writeoff_report import write_offs_in_window

START = datetime(2026, 6, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
INVOICE = new_id("inv", clock=CLOCK, random_source=lambda n: b"\x02" * n)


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
    handle.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-1', ?, '2026-05-01', '2026-05-31', 'paid', '2026-05-31',
                  '2026-06-30', 4000, 0, 0, 4000, 0, ?, ?)
        """,
        (INVOICE, CLIENT, now, now),
    )
    yield handle
    handle.close()


def _write_off(database: Database, *, day: str, cleared: int, reason: str) -> None:
    database.execute(
        """
        INSERT INTO audit_entries (
            id, at, actor, action, entity_type, entity_id, before_json, after_json
        ) VALUES (?, ?, 'nour', 'invoice.write_off', 'invoice', ?, ?, ?)
        """,
        (
            new_id("aud", clock=CLOCK, random_source=lambda _: (day.encode() * 10)[:10]),
            f"{day}T09:00:00+00:00",
            INVOICE,
            f'{{"outstanding_cents": {cleared}, "status": "part_paid"}}',
            '{"outstanding_cents": 0, "status": "paid"}',
        ),
    )
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, amount_cents, net_cents, tax_cents, reason, issued_on,
            created_at
        ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
        """,
        (
            new_id("crn", clock=CLOCK, random_source=lambda _: (day.encode() * 10)[:10]),
            f"CN-{day}",
            INVOICE,
            cleared,
            cleared,
            reason,
            day,
            format_instant(START),
        ),
    )


def test_a_write_off_carries_what_it_cleared_and_why(database: Database) -> None:
    _write_off(database, day="2026-06-10", cleared=4_000, reason="client closed")
    rows = write_offs_in_window(database, since="2026-06-01", until="2026-06-30")
    assert rows == [
        {
            "day": "2026-06-10",
            "invoice": "INV-1",
            "client": "NW-1",
            "name": "Northline",
            "actor": "nour",
            "amount_cents": 4_000,
            "reason": "client closed",
        }
    ]


def test_a_plain_credit_note_is_not_a_write_off(database: Database) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, amount_cents, net_cents, tax_cents, reason, issued_on,
            created_at
        ) VALUES (?, 'CN-9', ?, 500, 500, 0, 'price correction', '2026-06-10', ?)
        """,
        (
            new_id("crn", clock=CLOCK, random_source=lambda n: b"\x09" * n),
            INVOICE,
            format_instant(START),
        ),
    )
    assert write_offs_in_window(database, since="2026-06-01", until="2026-06-30") == []


def test_the_window_is_read_on_the_day_of_the_write_off(database: Database) -> None:
    _write_off(database, day="2026-07-02", cleared=1_000, reason="gone")
    assert write_offs_in_window(database, since="2026-06-01", until="2026-06-30") == []
    assert len(write_offs_in_window(database, since="2026-07-01", until="2026-07-31")) == 1


def test_an_unknown_client_is_a_refusal(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such client"):
        write_offs_in_window(database, since="2026-06-01", until="2026-06-30", client_code="ZZ-9")
