"""Whether the money is arriving faster than it did a year ago, month by month."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.receipts_pace import receipts_pace

NOW = format_instant(START)


def _payment(database: Database, *, reference: str, cents: int, on: str) -> None:
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method,
                              status, created_at)
        VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
        """,
        (f"pay-rp-{reference}", reference, CLIENT, on, cents, NOW),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _payment(database, reference="RP-1", cents=4000, on="2025-03-12")
    _payment(database, reference="RP-2", cents=5000, on="2026-03-12")
    return database


def test_the_month_is_read_against_the_same_month_last_year(bench: Database) -> None:
    rows = receipts_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["prior_month"] == "2025-03"
    assert rows[0]["received_cents"] == 5000
    assert rows[0]["prior_cents"] == 4000
    assert rows[0]["change_cents"] == 1000
    assert rows[0]["change_bp"] == 2500


def test_a_month_with_nothing_last_year_has_no_change(bench: Database) -> None:
    _payment(bench, reference="RP-3", cents=1000, on="2026-05-02")
    rows = receipts_pace(bench, since="2026-05-01", until="2026-05-31")
    assert rows[0]["prior_cents"] == 0
    assert "change_bp" not in rows[0]


def test_a_fall_reads_as_a_negative_change(bench: Database) -> None:
    bench.execute("UPDATE payments SET amount_cents = 2000 WHERE reference = 'RP-2'")
    rows = receipts_pace(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["change_bp"] == -5000


def test_a_window_without_receipts_has_no_rows(bench: Database) -> None:
    assert receipts_pace(bench, since="2026-08-01", until="2026-08-31") == []
