"""What each account owes once the credit it already holds is taken off.

The figure a credit controller works from is one number per client, so the tests that
matter are the three that make it: an unpaid invoice, money received and not applied, and
a client holding more credit than it owes.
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
from specima.store.exposure import exposure
from specima.store.migrations import apply_migrations

START = datetime(2026, 6, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    yield handle
    handle.close()


def _client(database: Database, *, code: str, suffix: str) -> str:
    ident = new_id("clt", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, ?, ?, 0, 30, ?, ?)
        """,
        (ident, code, f"{code} Water", now, now),
    )
    return ident


def _invoice(database: Database, *, client: str, suffix: str, total: int) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-05-01', '2026-05-31', 'issued', '2026-05-31', '2026-06-30',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (ident, f"INV-{suffix}", client, total, total, now, now),
    )
    return ident


def _payment(
    database: Database, *, client: str, suffix: str, amount: int, on: str = "2026-06-02"
) -> str:
    ident = new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, 'cash', 'received', ?)
        """,
        (ident, f"PAY-{suffix}", client, on, amount, format_instant(START)),
    )
    return ident


def test_an_unpaid_invoice_is_the_whole_exposure(database: Database) -> None:
    client = _client(database, code="NW-1", suffix="a")
    _invoice(database, client=client, suffix="1", total=10_000)
    rows = exposure(database, at="2026-06-30")
    assert rows == [
        {
            "client": "NW-1",
            "name": "NW-1 Water",
            "invoices": 1,
            "outstanding_cents": 10_000,
            "unapplied_cents": 0,
            "exposure_cents": 10_000,
        }
    ]


def test_money_received_and_not_applied_comes_off_the_exposure(database: Database) -> None:
    client = _client(database, code="NW-1", suffix="b")
    _invoice(database, client=client, suffix="2", total=10_000)
    _payment(database, client=client, suffix="p", amount=4_000)
    rows = exposure(database, at="2026-06-30")
    assert rows[0]["outstanding_cents"] == 10_000
    assert rows[0]["unapplied_cents"] == 4_000
    assert rows[0]["exposure_cents"] == 6_000


def test_a_client_in_credit_owes_nothing_and_is_still_listed(database: Database) -> None:
    client = _client(database, code="CR-9", suffix="c")
    _payment(database, client=client, suffix="q", amount=5_000)
    rows = exposure(database, at="2026-06-30")
    assert rows == [
        {
            "client": "CR-9",
            "name": "CR-9 Water",
            "invoices": 0,
            "outstanding_cents": 0,
            "unapplied_cents": 5_000,
            "exposure_cents": 0,
        }
    ]


def test_money_received_after_the_report_day_is_not_counted(database: Database) -> None:
    client = _client(database, code="NW-1", suffix="d")
    _invoice(database, client=client, suffix="3", total=10_000)
    _payment(database, client=client, suffix="late", amount=4_000, on="2026-06-29")
    rows = exposure(database, at="2026-06-05")
    assert rows[0]["unapplied_cents"] == 0
    assert rows[0]["exposure_cents"] == 10_000


def test_the_worst_exposure_is_first(database: Database) -> None:
    small = _client(database, code="SM-1", suffix="e")
    large = _client(database, code="LG-1", suffix="f")
    _invoice(database, client=small, suffix="4", total=1_000)
    _invoice(database, client=large, suffix="5", total=9_000)
    rows = exposure(database, at="2026-06-30")
    assert [row["client"] for row in rows] == ["LG-1", "SM-1"]


def test_a_malformed_day_is_refused(database: Database) -> None:
    with pytest.raises(InputError):
        exposure(database, at="June")
