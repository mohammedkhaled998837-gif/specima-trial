"""Client lifetime: who is still buying, and who has gone quiet.

The rules worth testing are that a draft or voided invoice is not work, that months are counted
on the calendar, and that an account is quiet only once it has been silent for longer than the
period asked for.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.client_lifetime import client_lifetime
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database, *, suffix: str, issued: str, cents: int = 1_000, status: str = "issued"
) -> None:
    tax = cents // 10
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1000, ?, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            CLIENT,
            issued,
            issued,
            status,
            issued,
            issued,
            cents - tax,
            tax,
            cents,
            NOW,
            NOW,
        ),
    )


def test_the_lifetime_is_the_first_and_last_invoice(database: Database) -> None:
    _invoice(database, suffix="a", issued="2026-01-10", cents=1_000)
    _invoice(database, suffix="b", issued="2026-04-10", cents=2_000)
    rows = client_lifetime(database, at="2026-04-30")
    assert [
        (row["first_on"], row["last_on"], row["invoices"], row["total_cents"]) for row in rows
    ] == [("2026-01-10", "2026-04-10", 2, 3_000)]
    # January to April is four calendar months of work, not three gaps.
    assert rows[0]["months_active"] == 4


def test_a_client_invoiced_recently_is_active(database: Database) -> None:
    _invoice(database, suffix="c", issued="2026-04-10")
    assert [row["state"] for row in client_lifetime(database, at="2026-05-01")] == ["active"]


def test_a_client_silent_for_longer_than_the_period_is_quiet(database: Database) -> None:
    _invoice(database, suffix="d", issued="2026-01-10")
    assert [row["state"] for row in client_lifetime(database, at="2026-08-01")] == ["quiet"]


def test_a_draft_is_not_work(database: Database) -> None:
    _invoice(database, suffix="e", issued="2026-01-10", status="draft")
    assert client_lifetime(database, at="2026-04-30") == []


def test_a_negative_quiet_period_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="cannot be negative"):
        client_lifetime(database, at="2026-04-30", quiet_months=-1)
