"""What arrived in a window, grouped by how it arrived.

The figures that should match the bank statement, the card acquirer and the till, so the
test that matters is that a reversed payment is not counted and that both ends of the window
are included.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.payment_receipts import receipts_by_method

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


def _payment(
    database: Database, *, suffix: str, on: str, amount: int, method: str, status: str = "received"
) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda n: suffix.encode() * n),
            f"PAY-{suffix}",
            CLIENT,
            on,
            amount,
            method,
            status,
            format_instant(START),
        ),
    )


def test_the_window_totals_each_method(database: Database) -> None:
    _payment(database, suffix="a", on="2026-06-02", amount=5000, method="bank_transfer")
    _payment(database, suffix="b", on="2026-06-03", amount=2000, method="cash")
    _payment(database, suffix="c", on="2026-06-04", amount=1000, method="bank_transfer")
    rows = receipts_by_method(database, since="2026-06-01", until="2026-06-30")
    assert rows[0] == {"method": "bank_transfer", "payments": 2, "amount_cents": 6000}
    assert rows[1] == {"method": "cash", "payments": 1, "amount_cents": 2000}


def test_a_reversed_payment_is_not_a_receipt(database: Database) -> None:
    _payment(database, suffix="r", on="2026-06-02", amount=5000, method="card", status="reversed")
    assert receipts_by_method(database, since="2026-06-01", until="2026-06-30") == []


def test_the_window_includes_its_first_and_last_day(database: Database) -> None:
    _payment(database, suffix="f", on="2026-06-01", amount=100, method="cash")
    _payment(database, suffix="l", on="2026-06-30", amount=100, method="cash")
    rows = receipts_by_method(database, since="2026-06-01", until="2026-06-30")
    assert rows == [{"method": "cash", "payments": 2, "amount_cents": 200}]


def test_a_reversed_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        receipts_by_method(database, since="2026-06-30", until="2026-06-01")
