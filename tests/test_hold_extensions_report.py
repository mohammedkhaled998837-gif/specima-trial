"""Hold extensions by month: what was asked for and what was granted.

The rules worth testing are that the month is the month of the request, that a refusal is counted
separately from an approval, and that the hours granted are only the approved ones.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.hold_extensions_report import hold_extensions_by_month

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _extension(
    database: Database, *, suffix: str, requested_at: str, hours: int, status: str
) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', '2026-07-01', '2026-07-01', 1, 'in_testing', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'ordered', '2026-07-01', '2026-07-08', 1000, 0)
        """,
        (test, sample, METHOD_ANALYTE),
    )
    database.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at, requested_by, status
        ) VALUES (?, ?, ?, 'instrument down', ?, 'nour', ?)
        """,
        (
            new_id("hex", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            test,
            hours,
            requested_at,
            status,
        ),
    )


def test_a_month_counts_requests_and_decisions(database: Database) -> None:
    _extension(
        database, suffix="a", requested_at="2026-07-02T09:00:00Z", hours=24, status="approved"
    )
    _extension(
        database, suffix="b", requested_at="2026-07-03T09:00:00Z", hours=48, status="refused"
    )
    _extension(
        database, suffix="c", requested_at="2026-07-04T09:00:00Z", hours=12, status="approved"
    )
    rows = hold_extensions_by_month(database, since="2026-07-01", until="2026-07-31")
    assert [
        (row["month"], row["requested"], row["approved"], row["refused"], row["hours_granted"])
        for row in rows
    ] == [("2026-07", 3, 2, 1, 36)]
    assert rows[0]["granted_bp"] == 6_666


def test_the_month_is_the_month_of_the_request(database: Database) -> None:
    _extension(
        database, suffix="d", requested_at="2026-06-30T23:00:00Z", hours=24, status="approved"
    )
    _extension(
        database, suffix="e", requested_at="2026-07-01T01:00:00Z", hours=24, status="approved"
    )
    rows = hold_extensions_by_month(database, since="2026-07-01", until="2026-07-31")
    assert [row["month"] for row in rows] == ["2026-07"]


def test_a_month_without_requests_is_not_listed(database: Database) -> None:
    assert hold_extensions_by_month(database, since="2026-08-01", until="2026-08-31") == []
