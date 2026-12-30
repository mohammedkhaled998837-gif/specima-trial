"""Days from collection to receipt: the part of the wait the laboratory does not control.

The rules worth testing are that a sample collected and received the same day counts as zero days,
that the horizon decides what counts as late, and that the mean is over the client's own samples.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.receipt_lag import days_between, receipt_lag

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(database: Database, *, suffix: str, collected: str, received: str) -> None:
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', ?, ?, 1, 'received', ?, ?)
        """,
        (
            new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"S-{suffix}",
            CLIENT,
            collected,
            received,
            NOW,
            NOW,
        ),
    )


def test_the_same_day_is_zero_days(database: Database) -> None:
    _sample(database, suffix="a", collected="2026-10-01", received="2026-10-01T15:00:00Z")
    rows = receipt_lag(database, since="2026-10-01", until="2026-10-31")
    assert [(row["samples"], row["mean_days"], row["worst_days"], row["late"]) for row in rows] == [
        (1, 0.0, 0, 0)
    ]


def test_the_horizon_decides_what_is_late(database: Database) -> None:
    _sample(database, suffix="b", collected="2026-10-01", received="2026-10-03T09:00:00Z")
    _sample(database, suffix="c", collected="2026-10-01", received="2026-10-08T09:00:00Z")
    rows = receipt_lag(database, since="2026-10-01", until="2026-10-31", horizon_days=3)
    assert [(row["samples"], row["late"], row["worst_days"]) for row in rows] == [(2, 1, 7)]
    assert rows[0]["mean_days"] == 4.5


def test_a_negative_horizon_is_refused(database: Database) -> None:
    with pytest.raises(InputError):
        receipt_lag(database, since="2026-10-01", until="2026-10-31", horizon_days=-1)


def test_days_between_reads_the_same_way() -> None:
    assert days_between("2026-10-01", "2026-10-08T09:00:00Z") == 7
