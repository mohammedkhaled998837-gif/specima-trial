"""What the samples that were turned away were worth.

Three rules carry the report: only a rejected sample's tests count as lost, a cancelled test is
worth nothing on either side, and the lost share is against everything ordered on the client's
samples in the same month.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.rejection_value import rejection_value

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(
    database: Database, *, suffix: str, status: str, collected: str = "2026-02-05T08:00:00Z"
) -> str:
    ident = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', ?, ?, ?, ?)
        """,
        (ident, f"S-{suffix}", CLIENT, collected, status, NOW, NOW),
    )
    return ident


def _test(
    database: Database, *, sample_id: str, suffix: str, price: int, status: str = "ordered"
) -> None:
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, '2026-02-05T08:00:00Z', '2026-02-15T08:00:00Z', ?, 0)
        """,
        (f"tst-{suffix}", sample_id, METHOD_ANALYTE, status, price),
    )


def test_a_rejected_sample_carries_its_ordered_value(database: Database) -> None:
    accepted = _sample(database, suffix="a", status="released")
    rejected = _sample(database, suffix="b", status="rejected")
    _test(database, sample_id=accepted, suffix="1", price=6_000)
    _test(database, sample_id=rejected, suffix="2", price=2_000)
    rows = rejection_value(database, since="2026-02-01", until="2026-02-28")
    assert [
        (row["samples"], row["rejected_samples"], row["lost_cents"], row["lost_bp"]) for row in rows
    ] == [(2, 1, 2_000, 2_500)]


def test_a_cancelled_test_is_worth_nothing_on_either_side(database: Database) -> None:
    rejected = _sample(database, suffix="c", status="rejected")
    _test(database, sample_id=rejected, suffix="3", price=2_000, status="cancelled")
    rows = rejection_value(database, since="2026-02-01", until="2026-02-28")
    assert [(row["lost_cents"], row["ordered_cents"]) for row in rows] == [(0, 0)]


def test_a_month_without_samples_says_nothing(database: Database) -> None:
    assert rejection_value(database, since="2026-08-01", until="2026-08-31") == []
